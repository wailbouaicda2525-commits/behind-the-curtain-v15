"""Official platform specs for the Shorts (TikTok / Facebook Reels / YouTube Shorts), the official YouTube
miniature derived from the cover idea, and the AI image source inside the generated cover
(owner, 2026-12-01: "add AI but keep the method · shorts on Facebook, TikTok, YouTube with each platform's
official specs · disable the long-form")."""
from __future__ import annotations

import datetime as dt
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

import cover_ai_image as cai
import cover_ideas as ci
import platform_specs as ps
import tiktok_oneframe_cover as tof

ROOT = Path(__file__).resolve().parents[1]
UTC = dt.timezone.utc


def _ffmpeg() -> str:
    return tof.ffmpeg_exe()


def _clip(path: Path, width: int, height: int, seconds: float = 2.0) -> Path:
    import subprocess

    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.check_call([
        _ffmpeg(), "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"testsrc=size={width}x{height}:rate=30",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-t", f"{seconds}",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path),
    ])
    return path


class OfficialSpecsTests(unittest.TestCase):
    def test_every_shorts_platform_has_its_official_9_16_spec(self):
        self.assertEqual(set(ps.PLATFORM_SPECS), {"tiktok", "facebook_reels", "youtube_shorts"})
        for platform, rules in ps.PLATFORM_SPECS.items():
            self.assertEqual((rules["width"], rules["height"]), (1080, 1920), platform)
            self.assertEqual(rules["aspect"], "9:16", platform)
            self.assertIn(rules["video_codec"], ("h264",), platform)
            self.assertEqual(rules["audio_codec"], "aac", platform)
        self.assertEqual(ps.spec("youtube_shorts")["max_seconds"], 180.0)          # official Shorts ceiling
        self.assertEqual(ps.spec("facebook_reels")["max_seconds"], 90.0)           # official Reels ceiling
        self.assertEqual((ps.spec("youtube_shorts")["thumbnail_width"], ps.spec("youtube_shorts")["thumbnail_height"]),
                         (1080, 1920))                                               # portrait Shorts thumbnail
        with self.assertRaises(KeyError):
            ps.spec("myspace")

    def test_master_is_checked_against_every_platform_and_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            master = _clip(Path(tmp) / "master_1080x1920.mp4", 1080, 1920, seconds=58.0)
            reports = ps.check_all(master, ["tiktok", "facebook_reels", "youtube_shorts"])
            self.assertEqual(set(reports), {"tiktok", "facebook_reels", "youtube_shorts"})
            for report in reports.values():
                self.assertEqual((report["width"], report["height"]), (1080, 1920))
                self.assertTrue(report["audio"])
                self.assertEqual(report["duration_seconds"], 58.0)
            # a landscape or low-resolution master violates every official spec
            bad = _clip(Path(tmp) / "bad_720x1280.mp4", 720, 1280, seconds=2.0)
            for platform in ps.PLATFORM_SPECS:
                with self.assertRaises(RuntimeError, msg=platform):
                    ps.check_video(bad, platform)
            # the duration limits are enforced too
            probe = tof.probe_video(master) | {"duration": 400.0}
            with self.assertRaises(RuntimeError):
                ps.check_video(master, "facebook_reels", probe=probe)
            with self.assertRaises(RuntimeError):
                ps.check_video(master, "youtube_shorts", probe=probe)
            ps.check_video(master, "tiktok", probe=probe)                           # TikTok allows it


class YouTubePackagingTests(unittest.TestCase):
    def test_title_ends_with_the_shorts_marker_within_the_official_limit(self):
        title = ps.youtube_title("The Berlin Blockade: the first battle of the Cold War " * 3)
        self.assertLessEqual(len(title), 100)
        self.assertTrue(title.endswith("#Shorts"))
        self.assertEqual(ps.youtube_title("Closed City #Shorts"), "Closed City #Shorts")

    def test_description_and_tags_respect_the_official_limits(self):
        description = ps.youtube_description("x" * 6000, "Berlin Blockade")
        self.assertLessEqual(len(description), 5000)
        self.assertIn("#Shorts", description)
        tags = ps.youtube_tags("Berlin Blockade")
        self.assertLessEqual(len(tags), 20)
        self.assertIn("berlin blockade", tags)

    def test_portrait_thumbnail_check_and_youtube_renderer(self):
        import v41_napoleon_story_publish as publisher
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            photo = root / "photo.jpg"
            Image.new("RGB", (1200, 1600), (80, 70, 60)).save(photo)
            idea, _ = ci.compose_idea("btc:berlin_blockade|yt", "BERLIN BLOCKADE")
            report = {"photo_path": str(photo), "cover": {"idea": idea.as_dict(), "name": "BERLIN BLOCKADE"}}
            out = publisher.render_youtube_thumbnail(report, "BERLIN BLOCKADE", root / "youtube.jpg")
            checked = ps.check_youtube_thumbnail(out)
            self.assertEqual((checked["width"], checked["height"]), (1080, 1920))
            self.assertLess(checked["bytes"], 2_000_000)
            landscape = root / "landscape.jpg"
            Image.new("RGB", (1280, 720), (120, 20, 20)).save(landscape)
            with self.assertRaises(RuntimeError):
                ps.check_youtube_thumbnail(landscape)


class CoverAiImageTests(unittest.TestCase):
    def test_prompt_describes_a_period_press_photo_and_forbids_text(self):
        prompt = cai.build_prompt("Berlin Blockade", "The airlift that saved a city")
        self.assertIn("Berlin Blockade", prompt)
        self.assertIn("archival press photograph", prompt)
        self.assertIn("No text", prompt)

    def test_every_engine_down_means_fallback_not_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(cai, "_generate_hf_gradio_flux", return_value=None), \
                 mock.patch.object(cai, "_gemini", return_value=None), \
                 mock.patch.object(cai, "_generate_ai_horde_art", return_value=None):
                self.assertIsNone(cai.generate_cover_image("Berlin Blockade", "", Path(tmp) / "ai.jpg"))

    def test_a_dead_tier_is_skipped_and_the_next_one_answers(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "ai.jpg"

            def engine(prompt, out_path, aspect="9:16"):
                Image.new("L", (768, 1280), 90).save(out_path, "JPEG")
                return out_path

            with mock.patch.object(cai, "_generate_hf_gradio_flux", side_effect=RuntimeError("ZeroGPU quota")), \
                 mock.patch.object(cai, "_gemini", side_effect=engine), \
                 mock.patch.object(cai, "_generate_ai_horde_art", return_value=None) as horde:
                result = cai.generate_cover_image("Berlin Blockade", "Airlift", out, aspect="9:16")
            self.assertEqual(result["engine"], "gemini")
            self.assertEqual(Path(result["path"]), out)
            self.assertTrue(any("ZeroGPU quota" in e for e in result["tier_errors"]))
            horde.assert_not_called()


class IdeaImageSourceTests(unittest.TestCase):
    def test_image_source_is_a_continuous_value_of_every_idea(self):
        self.assertIn("image_source", ci._CONTINUOUS)
        idea = ci.generate_idea("btc:berlin_blockade|abc")
        self.assertTrue(0.0 <= idea.image_source <= 1.0)
        self.assertEqual(ci.CoverIdea(**{**idea.as_dict(), "image_source": 0.1}).image_source_name(), "archival")
        self.assertEqual(ci.CoverIdea(**{**idea.as_dict(), "image_source": 0.9}).image_source_name(), "ai")
        # old history rows (before the field existed) still compare without error
        self.assertIsInstance(ci.idea_distance(idea, {k: v for k, v in idea.as_dict().items() if k != "image_source"}), float)

    def test_choose_image_uses_the_ai_photo_only_when_the_idea_and_the_switch_say_so(self):
        idea = ci.CoverIdea(**{**ci.generate_idea("btc:x|ai").as_dict(), "image_source": 0.9})
        archival = ci.CoverIdea(**{**idea.as_dict(), "image_source": 0.1})
        with tempfile.TemporaryDirectory() as tmp:
            ai_image = Path(tmp) / "ai" / "cover_ai.jpg"
            ai_image.parent.mkdir(parents=True)
            Image.new("L", (768, 1280), 80).save(ai_image, "JPEG")
            fake_photo = Path(tmp) / "photo.jpg"
            # Keep this unit test self-contained; production photo assets are not
            # guaranteed to be checked out in a clean CI workspace.
            Image.new("RGB", (1200, 1600), (70, 80, 90)).save(fake_photo, "JPEG")
            fake_choose = mock.Mock(return_value=(fake_photo, {"photo_mode": "manifest", "photo_path": str(fake_photo),
                                                                "photo_sha256": tof.sha256_file(fake_photo)}))
            result = {"path": str(ai_image), "engine": "gemini", "prompt": "p", "tier_errors": []}
            with mock.patch.object(tof, "choose_photo", fake_choose):
                with mock.patch.object(cai, "generate_cover_image", return_value=result) as gen:
                    # switch off -> archival, no generation at all
                    chosen, report = tof.choose_image(idea, {"qa": {"story_topic": "Berlin Blockade"}, "title": "Airlift"},
                                                      None, tmp, "auto", "", set(), False)
                    self.assertEqual(chosen, fake_photo)
                    gen.assert_not_called()
                    # switch on + AI idea -> AI image, marked as such
                    chosen, report = tof.choose_image(idea, {"qa": {"story_topic": "Berlin Blockade"}, "title": "Airlift"},
                                                      None, tmp, "auto", "", set(), True)
                    self.assertEqual(chosen, ai_image)
                    self.assertEqual(report["photo_mode"], "ai")
                    self.assertEqual(report["ai_engine"], "gemini")
                    self.assertEqual(report["photo_sha256"], tof.sha256_file(ai_image))
                    gen.assert_called_once()
                    # switch on + archival idea -> archival
                    chosen, report = tof.choose_image(archival, {"qa": {"story_topic": "Berlin Blockade"}, "title": "Airlift"},
                                                      None, tmp, "auto", "", set(), True)
                    self.assertEqual(chosen, fake_photo)
                    self.assertEqual(gen.call_count, 1)
                    # every engine down -> archival photo, story still ships
                    gen.return_value = None
                    chosen, report = tof.choose_image(idea, {"qa": {"story_topic": "Berlin Blockade"}, "title": "Airlift"},
                                                      None, tmp, "auto", "", set(), True)
                    self.assertEqual(chosen, fake_photo)
                    # an AI image already used by an older cover is refused like any other repeat
                    gen.return_value = result
                    chosen, report = tof.choose_image(idea, {"qa": {"story_topic": "Berlin Blockade"}, "title": "Airlift"},
                                                      None, tmp, "auto", "", {tof.sha256_file(ai_image)}, True)
                    self.assertEqual(chosen, fake_photo)
                    # an explicit photo override always wins
                    chosen, report = tof.choose_image(idea, {"qa": {}, "title": "x"}, None, tmp, "auto", fake_photo, set(), True)
                    self.assertEqual(chosen, fake_photo)


class OwnerSwitchesTests(unittest.TestCase):
    def test_scoped_switches_need_both_the_flag_and_the_token(self):
        import v41_napoleon_story_publish as pub

        with mock.patch.dict(os.environ, {}, clear=False):
            for key in (pub.YOUTUBE_ENABLED_ENV, pub.YOUTUBE_TOKEN_ENV, pub.COVER_AI_ENABLED_ENV, pub.COVER_AI_TOKEN_ENV):
                os.environ.pop(key, None)
            self.assertFalse(pub.youtube_shorts_authorized())
            self.assertFalse(pub.cover_ai_authorized())
            os.environ[pub.YOUTUBE_ENABLED_ENV] = "1"
            self.assertFalse(pub.youtube_shorts_authorized())
            os.environ[pub.YOUTUBE_TOKEN_ENV] = pub.YOUTUBE_APPROVAL
            self.assertTrue(pub.youtube_shorts_authorized())
            os.environ[pub.COVER_AI_ENABLED_ENV] = "1"
            os.environ[pub.COVER_AI_TOKEN_ENV] = pub.COVER_AI_APPROVAL
            self.assertTrue(pub.cover_ai_authorized())

    def test_youtube_daily_cap_counts_only_this_quota_day(self):
        import v41_napoleon_story_publish as pub

        now = dt.datetime(2026, 12, 2, 3, 30, tzinfo=UTC)            # 2026-12-01 19:30 Pacific
        history = [
            {"youtube_video_id": "a", "accepted_at_utc": "2026-12-02T02:00:00+00:00",
             "publication_kind": "peak_lunch"},   # same Pacific day, peak
            {"youtube_video_id": "c", "accepted_at_utc": "2026-12-02T02:30:00+00:00",
             "publication_kind": "random"},      # same Pacific day, random
            {"youtube_video_id": "b", "accepted_at_utc": "2026-12-01T02:00:00+00:00"},   # previous Pacific day
            {"accepted_at_utc": "2026-12-02T03:00:00+00:00"},                            # no Short uploaded
        ]
        self.assertEqual(pub.youtube_shorts_published_today(history, now), 2)
        self.assertEqual(pub.youtube_shorts_published_today([], now), 0)
        self.assertEqual(pub.youtube_shorts_published_today_by_kind(history, now, peak=True), 1)
        self.assertEqual(pub.youtube_shorts_published_today_by_kind(history, now, peak=False), 1)
        reserved = [
            {"youtube_video_id": f"r{i}", "accepted_at_utc": f"2026-12-02T02:{i*10:02d}:00Z",
             "publication_kind": "random"}
            for i in range(3)
        ]
        self.assertIn("reserved", pub.youtube_short_skip_reason(reserved, now, "random", cap=5))
        self.assertEqual(pub.youtube_short_skip_reason(reserved, now, "peak_lunch", cap=5), "")
        reserved.extend([
            {"youtube_video_id": "lunch", "accepted_at_utc": "2026-12-02T03:00:00Z", "publication_kind": "peak_lunch"},
            {"youtube_video_id": "dinner", "accepted_at_utc": "2026-12-02T03:10:00Z", "publication_kind": "peak_dinner"},
        ])
        self.assertIn("5 YouTube Shorts", pub.youtube_short_skip_reason(reserved, now, "peak_dinner", cap=5))
        self.assertEqual(pub.youtube_daily_cap(), pub.YOUTUBE_DAILY_CAP_DEFAULT)
        with mock.patch.dict(os.environ, {pub.YOUTUBE_DAILY_CAP_ENV: "3"}):
            self.assertEqual(pub.youtube_daily_cap(), 3)


class WorkflowPolicyTests(unittest.TestCase):
    def test_the_long_form_workflow_is_removed(self):
        import yaml

        self.assertFalse((ROOT / ".github/workflows" / "longform_doc_every_2days.yml").exists())
        pulse = yaml.safe_load((ROOT / ".github/workflows" / "napoleon_vvs_pulse.yml").read_text(encoding="utf-8"))
        self.assertNotIn("schedule", pulse[True])
        self.assertIn("workflow_dispatch", pulse[True])
        self.assertIn("external_cron", pulse[True]["workflow_dispatch"]["inputs"])
        publish_step = next(s for s in pulse["jobs"]["pulse"]["steps"] if "v41_napoleon_story_publish.py" in (s.get("run") or ""))
        env = publish_step["env"]
        self.assertEqual(env["V41_NAPOLEON_YOUTUBE_SHORTS_ENABLED"], "1")
        self.assertEqual(env["V41_NAPOLEON_YOUTUBE_SHORTS_APPROVAL_TOKEN"],
                         "OWNER-APPROVED-V41-NAPOLEON-YOUTUBE-SHORTS-OFFICIAL-SPECS-2026-12-01")
        self.assertEqual(env["V41_NAPOLEON_COVER_AI_IMAGES_ENABLED"], "1")
        self.assertEqual(env["V41_EXPECTED_YOUTUBE_CHANNEL_TITLE"], "Behind The Curtain")
        self.assertEqual(env["YOUTUBE_REFRESH_TOKEN"], "${{ secrets.YOUTUBE_REFRESH_TOKEN }}")
        self.assertEqual(env["GEMINI_API_KEY"], "${{ secrets.GEMINI_API_KEY }}")


if __name__ == "__main__":
    unittest.main()

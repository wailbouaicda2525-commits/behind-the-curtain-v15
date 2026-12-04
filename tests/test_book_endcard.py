"""The book appears only at the end on YouTube, never on TikTok or Facebook."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

import book_endcard as be
import tiktok_oneframe_cover as tof
import v41_napoleon_story_publish as story_publisher

ROOT = Path(__file__).resolve().parents[1]
try:
    tof.ffmpeg_exe()
    HAS_FFMPEG = True
except RuntimeError:  # pragma: no cover
    HAS_FFMPEG = False


def _fake_voice(text: str, mp3_path, **_) -> Path:
    """Stand-in for edge-tts (unreachable in tests): a real 2.5 s tone encoded as mp3."""
    mp3_path = Path(mp3_path)
    mp3_path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([tof.ffmpeg_exe(), "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=220:sample_rate=24000:duration=2.5",
                    "-c:a", "libmp3lame", str(mp3_path)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    return mp3_path


def _master(path: Path, seconds: float = 4.0, sar: str = "1") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([tof.ffmpeg_exe(), "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=size=1080x1920:rate=30:duration={seconds}",
                    "-f", "lavfi", "-i", f"sine=frequency=330:sample_rate=48000:duration={seconds}", "-map", "0:v", "-map", "1:a",
                    "-vf", f"setsar={sar}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
                    "-shortest", str(path)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    return path


class EndcardRenderTests(unittest.TestCase):
    def test_card_has_stream_identity_real_cover_and_buy_address(self):
        with tempfile.TemporaryDirectory() as tmp:
            linked = be.render_endcard(Path(tmp) / "linked.png", with_url=True)
            plain = be.render_endcard(Path(tmp) / "plain.png", with_url=False)
            for card in (linked, plain):
                self.assertEqual(card["canvas"], [1080, 1920])
                self.assertEqual(card["asin"], "B0HT8718HT")
                self.assertEqual(card["book"], "THE DECLASSIFIED VAULT")
                self.assertEqual(Path(card["cover"]), ROOT / "assets" / "book1_cover.png")
            self.assertEqual(linked["url"], "https://www.amazon.com/dp/B0HT8718HT")
            self.assertEqual(linked["button"], "AVAILABLE ON AMAZON")
            self.assertIsNone(plain["url"])                                               # alternate rendering
            self.assertEqual(plain["button"], "AVAILABLE NOW")
            self.assertIsNone(plain["url_bottom"])
            self.assertNotEqual(Path(linked["endcard_path"]).read_bytes(), Path(plain["endcard_path"]).read_bytes())
            # deterministic: the same card every time (no rotation, no template variants)
            again = be.render_endcard(Path(tmp) / "again.png", with_url=True)
            self.assertEqual(Path(linked["endcard_path"]).read_bytes(), Path(again["endcard_path"]).read_bytes())
            with Image.open(linked["endcard_path"]) as image:
                self.assertEqual(image.size, (1080, 1920))
                paper = image.convert("RGB").getpixel((100, 100))
                self.assertGreater(paper[0], paper[2])                                   # paper, not black
            # grid-safe: the whole card (cover, title, button, address) lives inside the TikTok safe band
            left, top, right, bottom = linked["book_box"]
            self.assertGreaterEqual(top, tof.GRID_SAFE_TOP)
            self.assertLessEqual(linked["url_bottom"], tof.GRID_SAFE_BOTTOM)
            self.assertGreaterEqual(left, 0)
            self.assertLessEqual(right, 1080)
            self.assertLess(bottom, linked["url_bottom"] - 100)
            self.assertLessEqual(plain["book_box"][3] + 300, tof.GRID_SAFE_BOTTOM)
            self.assertIn("amazon", be.VOICE_LINE_LINKED.lower())
            self.assertEqual(be.NARRATOR_VOICE[0], "en-GB-RyanNeural")

    def test_the_buy_line_names_the_book_and_the_address(self):
        footer = be.book_footer()
        self.assertIn("THE DECLASSIFIED VAULT", footer)
        self.assertIn("https://www.amazon.com/dp/B0HT8718HT", footer)


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg required")
class EndcardAppendTests(unittest.TestCase):
    def test_non_square_story_sar_is_normalized_before_concat(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            master = _master(root / "story_non_square_sar.mp4", seconds=2.0, sar="10240/10239")
            card = be.render_endcard(root / "card.png", with_url=True)
            output = be.append_endcard(master, card["endcard_path"], root / "with_card.mp4", 1.0)
            self.assertTrue(output.is_file())
            self.assertGreater(be.media_duration(output), be.media_duration(master))

    def test_youtube_ending_is_glued_after_the_last_frame_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            master = _master(root / "story.mp4", seconds=4.0)
            with mock.patch.object(be, "synthesize_voice", _fake_voice):
                prepared = be.prepare_book_endcards(master, root, {"duration_seconds": 4.0, "width": 1080, "height": 1920, "fps": 30.0, "frames": 120})
            self.assertEqual(prepared["status"], "appended")
            self.assertEqual(prepared["tiktok"], {"status": "not_shown"})
            self.assertFalse((root / "book_line_facebook.mp3").exists())
            for key, with_url in (("youtube", True),):
                clip = prepared[key]
                verification = clip["verification"]
                self.assertEqual(clip["with_url"], with_url)
                self.assertTrue(verification["verified"], verification["failures"])
                self.assertEqual(verification["before"]["frames"], 120)
                self.assertEqual(verification["after"]["frames"], 120 + int(round(clip["seconds"] * 30)))   # voice 2.5 s -> 4.0 s
                self.assertAlmostEqual(verification["after"]["duration"], 4.0 + clip["seconds"], delta=0.1)
                self.assertTrue(clip["voice"])
                self.assertGreater(verification["tail_rms"], 0.005)                                # the line is spoken in the tail
                self.assertTrue(Path(clip["video"]).exists())
            self.assertNotEqual(str(master), prepared["youtube"]["video"])
            self.assertEqual(prepared["youtube_media_qa"]["frames"], 120 + int(round(prepared["youtube"]["seconds"] * 30)))
            self.assertEqual((prepared["youtube_media_qa"]["width"], prepared["youtube_media_qa"]["height"]), (1080, 1920))
            # the official YouTube Shorts specs still hold after the short promotional tail
            import platform_specs as ps

            ps.check_all(prepared["youtube"]["video"], ["youtube_shorts"])
            summary = be.endcard_summary(prepared)
            self.assertEqual(summary["tiktok"], {"status": "not_shown"})
            self.assertEqual(summary["youtube"]["with_url"], True)
            self.assertNotIn("verification", json.dumps(summary))

    def test_when_the_voice_service_is_down_the_clip_still_ships_silently(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            master = _master(root / "story.mp4", seconds=4.0)
            with mock.patch.object(be, "synthesize_voice", side_effect=RuntimeError("edge-tts unreachable")):
                prepared = be.prepare_book_endcards(master, root, {"duration_seconds": 4.0, "width": 1080, "height": 1920, "fps": 30.0, "frames": 120})
            self.assertEqual(prepared["tiktok"], {"status": "not_shown"})
            for key in ("youtube",):
                clip = prepared[key]
                self.assertFalse(clip["voice"])
                self.assertIn("edge-tts unreachable", clip["voice_error"])
                self.assertEqual(clip["seconds"], be.MIN_ENDCARD_SECONDS)
                self.assertTrue(clip["verification"]["verified"], clip["verification"]["failures"])
                self.assertEqual(clip["verification"]["tail_rms"], 0.0)

    def test_verify_rejects_a_master_without_the_card(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            master = _master(root / "story.mp4", seconds=4.0)
            card = be.render_endcard(root / be.ENDCARD_NAME)
            verification = be.verify_endcard(master, master, card["endcard_path"], 4.0, voice=False)
            self.assertFalse(verification["verified"])
            self.assertTrue(any("frames" in f for f in verification["failures"]))
            other = root / "other.png"
            Image.new("RGB", (1080, 1920), (0, 0, 0)).save(other)
            out = be.append_endcard(master, other, root / "wrong.mp4", 4.0, voice=None)
            verification = be.verify_endcard(master, out, card["endcard_path"], 4.0, voice=False)
            self.assertFalse(verification["verified"])


MEDIA_QA = {"duration_seconds": 72.0, "width": 1080, "height": 1920, "fps": 30.0, "frames": 2160}


class PublisherWiringTests(unittest.TestCase):
    def _plan(self, root: Path, video: Path) -> Path:
        plan = {"created": True, "item": {
            "asset_local_path": str(video), "title": "Behind the Berlin Blockade?", "caption": "In 1948 Stalin closed every road.",
            "content_id": "napoleon-vvs-story-btc-berlin_blockade-book",
            "history_entry": {"id": "btc:berlin_blockade", "title": "Behind the Berlin Blockade?"},
            "qa": {"story_topic": "Berlin Blockade", "production_system": story_publisher.PRODUCTION_SYSTEM,
                   "source_manifest": str(root / "SOURCE_MANIFEST.json")},
        }}
        path = root / "plan.json"
        path.write_text(json.dumps(plan), encoding="utf-8")
        return path

    def _run(self, root: Path, video: Path, prepared, switch: bool, youtube: bool = False, facebook_youtube_only: bool = False):
        env = {story_publisher.ONEFRAME_ENABLED_ENV: "1", story_publisher.ONEFRAME_APPROVAL_TOKEN_ENV: story_publisher.ONEFRAME_APPROVAL,
               "SOCIAL_SLOT": "pulse-x", "NAPOLEON_VVS_LOCAL_DATE": "2026-12-01", "NAPOLEON_MIN_PUBLISH_INTERVAL_HOURS": "0"}
        if switch:
            env.update({story_publisher.BOOK_ENDCARD_ENABLED_ENV: "1", story_publisher.BOOK_ENDCARD_TOKEN_ENV: story_publisher.BOOK_ENDCARD_APPROVAL})
        if youtube:
            env.update({story_publisher.YOUTUBE_ENABLED_ENV: "1", story_publisher.YOUTUBE_TOKEN_ENV: story_publisher.YOUTUBE_APPROVAL})
        for key in (story_publisher.BOOK_ENDCARD_ENABLED_ENV, story_publisher.BOOK_ENDCARD_TOKEN_ENV,
                    story_publisher.YOUTUBE_ENABLED_ENV, story_publisher.YOUTUBE_TOKEN_ENV):
            os.environ.pop(key, None)
        yt_report = {"cover": {"name": "BERLIN BLOCKADE", "idea": {"align": 0.4}}, "photo_path": str(ROOT / "assets" / "book1_cover.png")}
        with (
            mock.patch.dict(os.environ, env, clear=False),
            mock.patch.object(story_publisher, "assert_authorized"),
            mock.patch.object(story_publisher, "validate_plan", return_value=(json.loads((root / "plan.json").read_text())["item"], video, MEDIA_QA)),
            mock.patch.object(story_publisher, "find_btc_tiktok_channel", return_value=("channel-1", "@behindthecurtain")),
            mock.patch.object(story_publisher, "prepare_tiktok_oneframe_asset", return_value=(video, yt_report)) as prepare,
            mock.patch.object(story_publisher, "publish_to_buffer", return_value={"post_id": "post-1", "status": "sending", "due_at": "x", "public_asset_url": "u"}) as buffer,
            mock.patch.object(story_publisher, "_wait_buffer_sent", return_value={"status": "sent", "externalLink": "https://tiktok.com/v/1"}),
            mock.patch.object(story_publisher, "fb_is_configured", return_value=True),
            mock.patch.object(story_publisher, "upload_fb_reel", return_value="fb-1") as fb,
            mock.patch.object(story_publisher, "render_youtube_thumbnail", return_value=root / "yt.jpg"),
            mock.patch.object(story_publisher, "publish_youtube_short", return_value={"youtube_video_id": "yt1", "youtube_url": "u"}) as publish_yt,
            mock.patch("book_endcard.prepare_book_endcards", prepared) as prepare_cards,
        ):
            history_path, receipt_path = root / "history.json", root / "receipt.json"
            history_path.write_text("[]", encoding="utf-8")
            code = story_publisher.publish_story(root / "plan.json", story_publisher.CONFIRM, True, history_path, receipt_path,
                                                 facebook_youtube_only=facebook_youtube_only)
        return dict(code=code, prepare_cards=prepare_cards, prepare=prepare, fb=fb, buffer=buffer, publish_yt=publish_yt,
                    row=json.loads(history_path.read_text(encoding="utf-8"))[-1], receipt=json.loads(receipt_path.read_text(encoding="utf-8")))

    def _prepared(self, root: Path):
        yt = root / "story-book-youtube.mp4"
        yt.write_bytes(b"1" * 64)

        def clip(path, with_url, seconds):
            return {"video": str(path), "with_url": with_url, "seconds": seconds, "voice": True, "verification": {"verified": True},
                    "endcard_path": "/x/card.png", "url": be.BOOK_URL if with_url else None}
        return {"status": "appended", "tiktok": {"status": "not_shown"}, "facebook": {"status": "not_shown"},
                "youtube": clip(yt, True, 6.4), "youtube_media_qa": {**MEDIA_QA, "duration_seconds": 78.4, "frames": 2352},
                "seconds": {"youtube": 6.4}}

    def test_tiktok_gets_original_story_even_if_clip_result_contains_a_tiktok_video(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            video = root / "story.mp4"
            video.write_bytes(b"0" * 64)
            self._plan(root, video)
            r = self._run(root, video, mock.Mock(side_effect=lambda *a, **k: self._prepared(root)), switch=True, youtube=True)
            self.assertEqual(r["code"], 0)
            r["prepare_cards"].assert_called_once_with(video, root, MEDIA_QA)           # linked ending built from the master
            self.assertEqual(r["prepare"].call_args.args[1], video)   # TikTok: original story + frame-0 cover
            self.assertEqual(r["fb"].call_args.args[0], video)                                        # Facebook: untouched story
            self.assertEqual(r["publish_yt"].call_args.args[1], root / "story-book-youtube.mp4") # YouTube: end card copy
            self.assertEqual(r["fb"].call_args.args[2], "In 1948 Stalin closed every road.")       # no book promotion on Facebook
            self.assertNotIn("amazon", r["buffer"].call_args.args[2])                             # TikTok caption: no link at all
            self.assertEqual(r["buffer"].call_args.args[2], "In 1948 Stalin closed every road.")
            self.assertEqual(r["row"]["book_endcard"]["tiktok"], {"status": "not_shown"})
            self.assertEqual(r["row"]["book_endcard"]["facebook"], {"status": "not_shown"})
            self.assertEqual(r["row"]["book_endcard"]["youtube"]["with_url"], True)
            self.assertNotIn("verification", json.dumps(r["row"]["book_endcard"]))
            self.assertEqual(r["receipt"]["book_endcard"]["status"], "appended")
            self.assertIn("https://www.amazon.com/dp/B0HT8718HT", r["receipt"]["book_url"])
            self.assertEqual(r["receipt"]["platform_specs"]["tiktok"]["duration_seconds"], 72.0)
            self.assertEqual(r["receipt"]["platform_specs"]["facebook_reels"]["duration_seconds"], 72.0)
            self.assertEqual(r["receipt"]["platform_specs"]["youtube_shorts"]["duration_seconds"], 78.4)
            self.assertEqual(r["receipt"]["duration_seconds"], 72.0)

    def test_facebook_youtube_only_never_sends_or_resolves_tiktok(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            video = root / "story.mp4"
            video.write_bytes(b"0" * 64)
            self._plan(root, video)
            with mock.patch.object(story_publisher, "resolve_tiktok_channel", side_effect=AssertionError("TikTok must not be used")):
                r = self._run(root, video, mock.Mock(side_effect=lambda *a, **k: self._prepared(root)),
                              switch=True, youtube=True, facebook_youtube_only=True)
            r["buffer"].assert_not_called()
            self.assertEqual(r["fb"].call_args.args[0], video)
            self.assertEqual(r["publish_yt"].call_args.args[1], root / "story-book-youtube.mp4")
            self.assertEqual(r["row"]["tiktok_status"], "skipped_by_owner")
            self.assertEqual(r["row"]["facebook_status"], "published")
            self.assertEqual(r["row"]["youtube_status"], "published")
            self.assertEqual(r["row"]["platforms"], ["facebook_reels", "youtube_shorts"])
            self.assertEqual(set(r["receipt"]["platform_specs"]), {"facebook_reels", "youtube_shorts"})

    def test_facebook_youtube_only_requires_youtube_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            video = root / "story.mp4"
            video.write_bytes(b"0" * 64)
            self._plan(root, video)
            with self.assertRaisesRegex(RuntimeError, "YouTube Shorts approval"):
                self._run(root, video, mock.Mock(), switch=False, youtube=False, facebook_youtube_only=True)

    def test_a_clip_failure_never_blocks_the_story(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            video = root / "story.mp4"
            video.write_bytes(b"0" * 64)
            self._plan(root, video)
            r = self._run(root, video, mock.Mock(side_effect=RuntimeError("ffmpeg exploded")), switch=True, youtube=True)
            self.assertEqual(r["code"], 0)
            self.assertEqual(r["prepare"].call_args.args[1], video)                              # the untouched master still ships
            self.assertEqual(r["fb"].call_args.args[0], video)
            self.assertEqual(r["row"]["book_endcard"]["status"], "failed")
            self.assertEqual(r["row"]["facebook_status"], "published")
            self.assertEqual(r["row"]["youtube_status"], "skipped_book_endcard_failed")
            r["publish_yt"].assert_not_called()

    def test_the_endcard_encode_survives_an_ffmpeg_without_fps_mode(self):
        """-fps_mode needs ffmpeg >= 5.1 and -vsync was removed in 8: pass neither as a flag.

        The 2026-12-03 pulse lost every YouTube Short because the end card hard-coded
        `-fps_mode`, so the encode must degrade instead of failing the upload.
        """
        import inspect
        import book_endcard

        body = inspect.getsource(book_endcard.append_endcard)
        self.assertIn('"-fps_mode", "passthrough"', body)
        self.assertIn("retrying without frame-rate passthrough", body)
        # The fallback is the plain encode: no -vsync (removed in ffmpeg 8) anywhere as an argv entry.
        self.assertNotIn('"-vsync"', body)
        self.assertNotIn("'-vsync'", body)

    def test_switch_off_leaves_everything_as_before(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            video = root / "story.mp4"
            video.write_bytes(b"0" * 64)
            self._plan(root, video)
            r = self._run(root, video, mock.Mock(), switch=False)
            self.assertEqual(r["code"], 0)
            r["prepare_cards"].assert_not_called()
            self.assertEqual(r["fb"].call_args.args[0], video)
            self.assertEqual(r["fb"].call_args.args[2], "In 1948 Stalin closed every road.")                 # no buy line
            self.assertEqual(r["row"]["book_endcard"], {"status": "disabled"})
            self.assertIsNone(r["receipt"]["book_url"])

    def test_the_switch_needs_flag_and_token_and_is_armed_in_the_workflow(self):
        import yaml

        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(story_publisher.BOOK_ENDCARD_ENABLED_ENV, None)
            os.environ.pop(story_publisher.BOOK_ENDCARD_TOKEN_ENV, None)
            self.assertFalse(story_publisher.book_endcard_authorized())
            os.environ[story_publisher.BOOK_ENDCARD_ENABLED_ENV] = "1"
            self.assertFalse(story_publisher.book_endcard_authorized())
            os.environ[story_publisher.BOOK_ENDCARD_TOKEN_ENV] = story_publisher.BOOK_ENDCARD_APPROVAL
            self.assertTrue(story_publisher.book_endcard_authorized())
        pulse = yaml.safe_load((ROOT / ".github/workflows" / "napoleon_vvs_pulse.yml").read_text(encoding="utf-8"))
        publish_step = next(s for s in pulse["jobs"]["pulse"]["steps"] if "v41_napoleon_story_publish.py" in (s.get("run") or ""))
        self.assertEqual(publish_step["env"][story_publisher.BOOK_ENDCARD_ENABLED_ENV], "1")
        self.assertEqual(publish_step["env"][story_publisher.BOOK_ENDCARD_TOKEN_ENV], story_publisher.BOOK_ENDCARD_APPROVAL)
        generator_step = next(s for s in pulse["jobs"]["pulse"]["steps"] if "v41_napoleon_short_generator.py" in (s.get("run") or ""))
        self.assertNotIn(story_publisher.BOOK_ENDCARD_ENABLED_ENV, generator_step.get("env") or {})   # publish-time only


if __name__ == "__main__":
    unittest.main()

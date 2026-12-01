"""The owner's book, shown ONCE at the very end of every story (owner, 2026-12-01: "add my book, only shown at
the end so they buy it" — https://www.amazon.com/dp/B0HT8718HT)."""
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


def _master(path: Path, seconds: float = 4.0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([tof.ffmpeg_exe(), "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=size=1080x1920:rate=30:duration={seconds}",
                    "-f", "lavfi", "-i", f"sine=frequency=330:sample_rate=48000:duration={seconds}", "-map", "0:v", "-map", "1:a",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
                    "-shortest", str(path)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    return path


class EndcardRenderTests(unittest.TestCase):
    def test_the_card_is_the_stream_identity_with_the_real_book_cover(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "card.png"
            first = be.render_endcard(out)
            self.assertEqual(first["canvas"], [1080, 1920])
            self.assertEqual(first["asin"], "B0HT8718HT")
            self.assertEqual(first["url"], "https://www.amazon.com/dp/B0HT8718HT")
            self.assertEqual(first["seconds"], 4.0)
            self.assertEqual(Path(first["cover"]), ROOT / "assets" / "book1_cover.png")
            # deterministic: the same card every time (no rotation, no template variants)
            second = Path(tmp) / "card2.png"
            be.render_endcard(second)
            self.assertEqual(out.read_bytes(), second.read_bytes())
            with Image.open(out) as image:
                self.assertEqual(image.size, (1080, 1920))
                paper = image.convert("RGB").getpixel((100, 100))
                self.assertGreater(paper[0], paper[2])                                   # paper, not black
            # grid-safe: the whole card (cover, title, button, address) lives inside the TikTok safe band
            left, top, right, bottom = first["book_box"]
            self.assertGreaterEqual(top, tof.GRID_SAFE_TOP)
            self.assertLessEqual(first["url_bottom"], tof.GRID_SAFE_BOTTOM)
            self.assertGreaterEqual(left, 0)
            self.assertLessEqual(right, 1080)
            self.assertLess(bottom, first["url_bottom"] - 100)

    def test_the_buy_line_names_the_book_and_the_address(self):
        footer = be.book_footer()
        self.assertIn("THE DECLASSIFIED VAULT", footer)
        self.assertIn("https://www.amazon.com/dp/B0HT8718HT", footer)


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg required")
class EndcardAppendTests(unittest.TestCase):
    def test_the_card_is_glued_after_the_last_frame_and_nothing_else_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            master = _master(root / "story.mp4", seconds=4.0)
            out, qa, report = be.append_book_endcard(master, root, {"duration_seconds": 4.0, "width": 1080, "height": 1920, "fps": 30.0, "frames": 120})
            self.assertEqual(out, root / "story-book.mp4")
            self.assertTrue((root / be.ENDCARD_NAME).exists())
            verification = report["verification"]
            self.assertTrue(verification["verified"], verification["failures"])
            self.assertEqual(verification["before"]["frames"], 120)
            self.assertEqual(verification["after"]["frames"], 240)                       # + 4 s x 30 fps
            self.assertAlmostEqual(verification["after"]["duration"], 8.0, delta=0.1)
            self.assertEqual(verification["card_mad"] < 14, True)
            self.assertEqual(verification["tail_rms"], 0.0)                                 # silent tail, narration untouched
            self.assertEqual((qa["width"], qa["height"]), (1080, 1920))
            self.assertEqual(qa["frames"], 240)
            self.assertAlmostEqual(qa["duration_seconds"], 8.0, delta=0.1)
            # the official specs still hold on the longer master
            import platform_specs as ps

            ps.check_all(out, ["tiktok", "facebook_reels", "youtube_shorts"])

    def test_verify_rejects_a_master_without_the_card(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            master = _master(root / "story.mp4", seconds=4.0)
            card = be.render_endcard(root / be.ENDCARD_NAME)
            verification = be.verify_endcard(master, master, card["endcard_path"])
            self.assertFalse(verification["verified"])
            self.assertTrue(any("frames" in f for f in verification["failures"]))
            # and a card that is not the rendered one
            other = root / "other.png"
            Image.new("RGB", (1080, 1920), (0, 0, 0)).save(other)
            out = be.append_endcard(master, other, root / "wrong.mp4")
            verification = be.verify_endcard(master, out, card["endcard_path"])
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

    def _run(self, root: Path, video: Path, appended, switch: bool):
        env = {story_publisher.ONEFRAME_ENABLED_ENV: "1", story_publisher.ONEFRAME_APPROVAL_TOKEN_ENV: story_publisher.ONEFRAME_APPROVAL,
               "SOCIAL_SLOT": "pulse-x", "NAPOLEON_VVS_LOCAL_DATE": "2026-12-01", "NAPOLEON_MIN_PUBLISH_INTERVAL_HOURS": "0"}
        if switch:
            env.update({story_publisher.BOOK_ENDCARD_ENABLED_ENV: "1", story_publisher.BOOK_ENDCARD_TOKEN_ENV: story_publisher.BOOK_ENDCARD_APPROVAL})
        for key in (story_publisher.BOOK_ENDCARD_ENABLED_ENV, story_publisher.BOOK_ENDCARD_TOKEN_ENV,
                    story_publisher.YOUTUBE_ENABLED_ENV, story_publisher.YOUTUBE_TOKEN_ENV):
            os.environ.pop(key, None)
        with (
            mock.patch.dict(os.environ, env, clear=False),
            mock.patch.object(story_publisher, "assert_authorized"),
            mock.patch.object(story_publisher, "validate_plan", return_value=(json.loads((root / "plan.json").read_text())["item"], video, MEDIA_QA)),
            mock.patch.object(story_publisher, "find_btc_tiktok_channel", return_value=("channel-1", "@behindthecurtain")),
            mock.patch.object(story_publisher, "prepare_tiktok_oneframe_asset", return_value=(video, {"cover_frames": 1, "photo_sha256": "ph1", "cover": {}})) as prepare,
            mock.patch.object(story_publisher, "publish_to_buffer", return_value={"post_id": "post-1", "status": "sending", "due_at": "x", "public_asset_url": "u"}),
            mock.patch.object(story_publisher, "_wait_buffer_sent", return_value={"status": "sent", "externalLink": "https://tiktok.com/v/1"}),
            mock.patch.object(story_publisher, "fb_is_configured", return_value=True),
            mock.patch.object(story_publisher, "upload_fb_reel", return_value="fb-1") as fb,
            mock.patch("book_endcard.append_book_endcard", appended) as append,
        ):
            history_path, receipt_path = root / "history.json", root / "receipt.json"
            history_path.write_text("[]", encoding="utf-8")
            code = story_publisher.publish_story(root / "plan.json", story_publisher.CONFIRM, True, history_path, receipt_path)
        return code, append, fb, prepare, json.loads(history_path.read_text(encoding="utf-8"))[-1], json.loads(receipt_path.read_text(encoding="utf-8"))

    def test_switch_on_appends_the_card_before_the_cover_and_ends_the_descriptions_with_the_book(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            video = root / "story.mp4"
            video.write_bytes(b"0" * 64)
            longer = root / "story-book.mp4"
            longer.write_bytes(b"1" * 64)
            self._plan(root, video)
            appended = mock.Mock(return_value=(longer, {**MEDIA_QA, "duration_seconds": 76.0, "frames": 2280},
                                                {"status": "appended", "endcard_path": "/x/book_endcard.png", "asin": "B0HT8718HT",
                                                 "url": be.BOOK_URL, "book": be.BOOK_TITLE, "seconds": 4.0, "verification": {"verified": True}}))
            code, append, fb, prepare, row, receipt = self._run(root, video, appended, switch=True)
            self.assertEqual(code, 0)
            append.assert_called_once_with(video, root, MEDIA_QA)                      # the master gets the card FIRST …
            self.assertEqual(prepare.call_args.args[1], longer)                       # … then the frame-0 cover on that master
            self.assertEqual(fb.call_args.args[0], longer)                            # Facebook receives master + card
            self.assertTrue(fb.call_args.args[2].endswith(be.book_footer()))           # the buy line at the END of the description
            self.assertEqual(row["book_endcard"]["status"], "appended")
            self.assertNotIn("verification", row["book_endcard"])
            self.assertEqual(receipt["book_endcard"]["verification"]["verified"], True)
            self.assertEqual(receipt["book_url"], "https://www.amazon.com/dp/B0HT8718HT")
            self.assertEqual(receipt["platform_specs"]["facebook_reels"]["duration_seconds"], 76.0)   # specs checked on the longer master

    def test_a_card_failure_never_blocks_the_story(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            video = root / "story.mp4"
            video.write_bytes(b"0" * 64)
            self._plan(root, video)
            code, append, fb, prepare, row, receipt = self._run(root, video, mock.Mock(side_effect=RuntimeError("ffmpeg exploded")), switch=True)
            self.assertEqual(code, 0)
            self.assertEqual(prepare.call_args.args[1], video)                        # the untouched master still ships
            self.assertEqual(row["book_endcard"]["status"], "failed")
            self.assertIn("ffmpeg exploded", row["book_endcard"]["error"])
            self.assertEqual(row["facebook_status"], "published")

    def test_switch_off_leaves_everything_as_before(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            video = root / "story.mp4"
            video.write_bytes(b"0" * 64)
            self._plan(root, video)
            code, append, fb, prepare, row, receipt = self._run(root, video, mock.Mock(), switch=False)
            self.assertEqual(code, 0)
            append.assert_not_called()
            self.assertEqual(fb.call_args.args[0], video)
            self.assertEqual(fb.call_args.args[2], "In 1948 Stalin closed every road.")               # no buy line
            self.assertEqual(row["book_endcard"], {"status": "disabled"})
            self.assertEqual(receipt["book_url"], None)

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

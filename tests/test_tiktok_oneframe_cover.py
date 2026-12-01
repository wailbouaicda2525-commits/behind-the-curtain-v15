"""TikTok ONE-FRAME clean cover ("Sunny Day" style): layout, policy, baking and publisher wiring."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image, ImageDraw

import tiktok_oneframe_cover as oneframe
import v41_napoleon_story_publish as story_publisher

ROOT = Path(__file__).resolve().parents[1]


def _ffmpeg_from_imageio():
    try:
        import imageio_ffmpeg  # type: ignore

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


HAS_FFMPEG = bool(shutil.which("ffmpeg")) or bool(_ffmpeg_from_imageio())
HAS_CV2 = oneframe.cv2 is not None


def _synthetic_photo(path: Path, size=(900, 700), seed=3) -> Path:
    """A non-photographic stand-in for the real image (gradient + shapes)."""
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:size[1], 0:size[0]]
    base = ((x / size[0]) * 160 + 60).astype(np.uint8)
    img = np.stack([base, base // 2, 255 - base], axis=2).astype(np.float64)
    img += rng.normal(0, 12, size=(size[1], size[0], 1))
    img = np.clip(img, 0, 255).astype(np.uint8)
    image = Image.fromarray(img, "RGB")
    draw = ImageDraw.Draw(image)
    draw.ellipse((size[0] // 4, size[1] // 4, 3 * size[0] // 4, 3 * size[1] // 4), fill=(230, 225, 215))
    image.save(path, quality=95)
    return path


class OneFramePolicyTests(unittest.TestCase):
    def test_one_frame_is_one_thirtieth_and_thumbnail_offset_is_zero_ms(self):
        policy = oneframe.oneframe_policy()
        self.assertEqual(policy["cover_frames"], 1)
        self.assertEqual(policy["cover_frame_index"], 0)
        self.assertAlmostEqual(policy["cover_seconds"], 1 / 30, places=4)
        self.assertAlmostEqual(policy["live_video_starts_at_seconds"], 0.0333, places=4)
        self.assertEqual(policy["audio_starts_at_seconds"], 0.0)
        self.assertEqual(policy["thumbnail_offset_ms"], 0)
        self.assertEqual(oneframe.ONEFRAME_THUMBNAIL_OFFSET_MS, 0)
        self.assertEqual((oneframe.CANVAS_W, oneframe.CANVAS_H, oneframe.FPS), (1080, 1920, 30))


class BigNameTests(unittest.TestCase):
    def test_name_prefers_override_then_story_topic_then_title_without_question_marks(self):
        item = {"title": "What Secret Ship Did the CIA Build?", "qa": {"story_topic": "Project Azorian"}}
        self.assertEqual(oneframe.big_name(item), "PROJECT AZORIAN")
        self.assertEqual(oneframe.big_name(item, "Glomar Explorer"), "GLOMAR EXPLORER")
        self.assertEqual(oneframe.big_name({"title": "What daily life was like behind the Berlin Wall?"}),
                         "WHAT DAILY LIFE WAS LIKE")   # never more than five words
        self.assertEqual(oneframe.big_name({}), "")

    def test_fit_uses_largest_size_with_balanced_lines(self):
        lines, size, _font = oneframe.fit_big_name("EAST BERLIN")
        self.assertEqual(lines, ["EAST", "BERLIN"])
        self.assertEqual(size, oneframe.TITLE_SIZES[0])
        lines, size, _font = oneframe.fit_big_name("JUNE 1962 ALCATRAZ ESCAPE")
        self.assertEqual(lines, ["JUNE 1962", "ALCATRAZ", "ESCAPE"])
        self.assertLess(size, oneframe.TITLE_SIZES[0])
        lines, _size, _font = oneframe.fit_big_name("X " * 40)
        self.assertLessEqual(len(lines), oneframe.TITLE_MAX_LINES)
        with self.assertRaises(ValueError):
            oneframe.fit_big_name("   ")

    def test_break_balanced_lines_never_exceeds_width_or_line_count(self):
        font = oneframe._load_font(100)
        lines = oneframe.break_balanced_lines(["NUCLEAR", "FALSE", "ALARM"], 3, 600, font)
        self.assertEqual(lines, ["NUCLEAR", "FALSE", "ALARM"])
        self.assertIsNone(oneframe.break_balanced_lines(["NUCLEAR", "FALSE", "ALARM"], 2, 600, font))
        self.assertIsNone(oneframe.break_balanced_lines(["NUCLEAR"], 2, 10, font))


class LayoutAndRenderTests(unittest.TestCase):
    def _layout_for(self, name):
        lines, size, font = oneframe.fit_big_name(name)
        return oneframe.compute_layout(lines, size, font)

    def test_every_key_element_stays_inside_the_tiktok_grid_safe_zone(self):
        for name in ("EAST BERLIN", "JUNE 1962 ALCATRAZ ESCAPE", "ALCATRAZ", "1983 SOVIET NUCLEAR FALSE ALARM"):
            layout = self._layout_for(name)
            self.assertTrue(layout.inside_grid_safe_zone(), name)
            self.assertEqual(layout.photo[2] - layout.photo[0], 840)
            self.assertLessEqual(layout.photo[3], oneframe.GRID_SAFE_BOTTOM)
            self.assertGreaterEqual(layout.name_box[1], oneframe.GRID_SAFE_TOP)
            self.assertGreaterEqual(layout.photo[3] - layout.photo[1], 420)

    def test_render_produces_1080x1920_paper_cover_with_duotone_photo(self):
        with tempfile.TemporaryDirectory() as tmp:
            photo = _synthetic_photo(Path(tmp) / "photo.jpg")
            out = Path(tmp) / "cover.png"
            report = oneframe.render_clean_cover(photo, "east berlin", out)
            self.assertEqual(report["name_lines"], ["EAST", "BERLIN"])
            self.assertEqual(report["canvas"], [1080, 1920])
            with Image.open(out) as img:
                self.assertEqual(img.size, (1080, 1920))
                pixels = np.asarray(img.convert("RGB"))
            self.assertLess(int(np.abs(pixels[5, 5].astype(int) - np.array(oneframe.PAPER)).sum()), 40)
            photo_px = pixels[1450:1600, 150:930].reshape(-1, 3).mean(axis=0)
            self.assertGreater(photo_px[0], photo_px[1] + 40)        # crimson duotone, never natural colour
            self.assertLessEqual(report["layout"]["photo"][3], oneframe.GRID_SAFE_BOTTOM)
            self.assertEqual(len(report["cover_sha256"]), 64)

    def test_natural_tone_and_signature_are_opt_in(self):
        with tempfile.TemporaryDirectory() as tmp:
            photo = _synthetic_photo(Path(tmp) / "photo.jpg")
            natural = oneframe.render_clean_cover(photo, "ALCATRAZ", Path(tmp) / "n.png", tone="natural")
            self.assertIsNone(natural["layout"]["signature"])
            signed = oneframe.render_clean_cover(photo, "ALCATRAZ", Path(tmp) / "s.png", signature="Behind the Curtain")
            self.assertIsNotNone(signed["layout"]["signature"])
            self.assertLessEqual(signed["layout"]["signature"][3], oneframe.GRID_SAFE_BOTTOM)


class PublisherWiringTests(unittest.TestCase):
    def test_oneframe_switch_requires_both_env_and_token(self):
        with mock.patch.dict(os.environ, {"V41_NAPOLEON_TIKTOK_ONEFRAME_COVER_ENABLED": "1"}, clear=False):
            os.environ.pop("V41_NAPOLEON_TIKTOK_ONEFRAME_COVER_APPROVAL_TOKEN", None)
            self.assertFalse(story_publisher.oneframe_cover_authorized())
        with mock.patch.dict(os.environ, {
            "V41_NAPOLEON_TIKTOK_ONEFRAME_COVER_ENABLED": "1",
            "V41_NAPOLEON_TIKTOK_ONEFRAME_COVER_APPROVAL_TOKEN": story_publisher.ONEFRAME_APPROVAL,
        }, clear=False):
            self.assertTrue(story_publisher.oneframe_cover_authorized())

    def test_disabled_switch_keeps_master_story_and_no_thumbnail_metadata(self):
        video = Path("story.mp4")
        self.assertEqual(story_publisher.build_tiktok_asset({}, video, False), (video, None, None))

    def test_enabled_switch_uses_baked_asset_and_offset_zero(self):
        video = Path("story.mp4")
        baked = Path("story-tiktok-oneframe.mp4")
        with mock.patch.object(story_publisher, "prepare_tiktok_oneframe_asset",
                               return_value=(baked, {"cover_frames": 1})) as prepare:
            path, offset, report = story_publisher.build_tiktok_asset({"qa": {}}, video, True)
        self.assertEqual((path, offset), (baked, 0))
        self.assertEqual(report["cover_frames"], 1)
        prepare.assert_called_once()
        self.assertEqual(prepare.call_args.args[1], video)

    def _plan(self, root: Path) -> dict:
        video = root / "story.mp4"
        video.write_bytes(b"0" * 64)
        plan = {"created": True, "item": {
            "asset_local_path": str(video), "title": "Behind the Berlin Wall?", "caption": "caption",
            "content_id": "napoleon-vvs-story-btc-east-berlin-20261201",
            "history_entry": {"id": "btc:east_berlin", "title": "Behind the Berlin Wall?"},
            "qa": {"story_topic": "East Berlin", "production_system": "NAPOLEON VVS",
                   "source_manifest": str(root / "SOURCE_MANIFEST.json")},
        }}
        (root / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
        return plan

    def test_publish_story_sends_oneframe_asset_to_tiktok_with_offset_zero_and_master_to_facebook(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan = self._plan(root)
            baked = root / "tiktok_oneframe" / "story-tiktok-oneframe.mp4"
            baked.parent.mkdir(parents=True, exist_ok=True)
            baked.write_bytes(b"1" * 64)
            report = {"cover_frames": 1, "photo_sha256": "ph1",
                      "cover": {"name": "EAST BERLIN", "cover_sha256": "abc"},
                      "verification": {"verified": True, "tiktok_asset_sha256": "def", "audio_identical": True}}
            env = {"V41_NAPOLEON_TIKTOK_ONEFRAME_COVER_ENABLED": "1",
                   "V41_NAPOLEON_TIKTOK_ONEFRAME_COVER_APPROVAL_TOKEN": story_publisher.ONEFRAME_APPROVAL,
                   "SOCIAL_SLOT": "us-0030", "NAPOLEON_VVS_LOCAL_DATE": "2026-12-01"}
            with (
                mock.patch.dict(os.environ, env, clear=False),
                mock.patch.object(story_publisher, "assert_authorized"),
                mock.patch.object(story_publisher, "validate_plan", return_value=(plan["item"], root / "story.mp4", {"duration_seconds": 58.0, "width": 1080, "height": 1920, "fps": 30.0, "frames": 1740})),
                mock.patch.object(story_publisher, "find_btc_tiktok_channel", return_value=("channel-1", "@behindthecurtain")),
                mock.patch.object(story_publisher, "prepare_tiktok_oneframe_asset", return_value=(baked, report)) as prepare,
                mock.patch.object(story_publisher, "publish_to_buffer", return_value={"post_id": "post-1", "status": "sending", "due_at": "x", "public_asset_url": "u"}) as publish,
                mock.patch.object(story_publisher, "_wait_buffer_sent", return_value={"status": "sent", "externalLink": "https://tiktok.com/v/1"}),
                mock.patch.object(story_publisher, "fb_is_configured", return_value=True),
                mock.patch.object(story_publisher, "upload_fb_reel", return_value="fb-1") as fb,
            ):
                history_path, receipt_path = root / "history.json", root / "receipt.json"
                self.assertEqual(story_publisher.publish_story(root / "plan.json", story_publisher.CONFIRM, True,
                                                               history_path, receipt_path), 0)
            self.assertEqual(publish.call_args.args[1], str(baked))
            self.assertEqual(publish.call_args.kwargs["thumbnail_offset_ms"], 0)
            self.assertEqual(prepare.call_args.kwargs["work_dir"], (root / "story.mp4").parent / "tiktok_oneframe")
            self.assertEqual(fb.call_args.args[0], root / "story.mp4")          # master goes to Facebook
            self.assertIsNone(fb.call_args.kwargs["thumb_path"])
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            self.assertTrue(receipt["tiktok_oneframe_cover"])
            self.assertEqual(receipt["thumbnail_offset_ms"], 0)
            self.assertEqual(receipt["tiktok_cover"]["name"], "EAST BERLIN")
            self.assertTrue(receipt["tiktok_cover"]["verified"])
            self.assertFalse(receipt["crossposted_same_asset"])
            self.assertFalse(receipt["custom_miniature"])
            row = json.loads(history_path.read_text(encoding="utf-8"))[-1]
            self.assertTrue(row["tiktok_oneframe_cover"])
            self.assertEqual(row["thumbnail_offset_ms"], 0)
            self.assertEqual(row["tiktok_cover_photo_sha256"], "ph1")
            self.assertEqual(row["tiktok_cover_sha256"], "abc")
            self.assertTrue(row["tiktok_cover_unique"])                  # first miniature of the stream

    def test_publish_story_without_switch_keeps_legacy_no_thumbnail_request(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan = self._plan(root)
            os.environ.pop("V41_NAPOLEON_TIKTOK_ONEFRAME_COVER_ENABLED", None)
            with (
                mock.patch.dict(os.environ, {"SOCIAL_SLOT": "us-0030"}, clear=False),
                mock.patch.object(story_publisher, "assert_authorized"),
                mock.patch.object(story_publisher, "validate_plan", return_value=(plan["item"], root / "story.mp4", {"duration_seconds": 58.0, "width": 1080, "height": 1920, "fps": 30.0, "frames": 1740})),
                mock.patch.object(story_publisher, "find_btc_tiktok_channel", return_value=("channel-1", "@behindthecurtain")),
                mock.patch.object(story_publisher, "prepare_tiktok_oneframe_asset") as prepare,
                mock.patch.object(story_publisher, "publish_to_buffer", return_value={"post_id": "post-1", "status": "sending", "due_at": "x", "public_asset_url": "u"}) as publish,
                mock.patch.object(story_publisher, "_wait_buffer_sent", return_value={"status": "sent"}),
                mock.patch.object(story_publisher, "fb_is_configured", return_value=True),
                mock.patch.object(story_publisher, "upload_fb_reel", return_value="fb-1"),
            ):
                story_publisher.publish_story(root / "plan.json", story_publisher.CONFIRM, True,
                                              root / "history.json", root / "receipt.json")
            prepare.assert_not_called()
            self.assertEqual(publish.call_args.args[1], str(root / "story.mp4"))
            self.assertIsNone(publish.call_args.kwargs["thumbnail_offset_ms"])
            receipt = json.loads((root / "receipt.json").read_text(encoding="utf-8"))
            self.assertFalse(receipt["tiktok_oneframe_cover"])
            self.assertTrue(receipt["crossposted_same_asset"])


@unittest.skipUnless(HAS_FFMPEG and HAS_CV2, "ffmpeg + OpenCV required for the baking test")
class BakeAndVerifyTests(unittest.TestCase):
    def _master(self, root: Path) -> Path:
        cmd = [oneframe.ffmpeg_exe(), "-y", "-v", "error",
               "-f", "lavfi", "-i", "testsrc2=size=1080x1920:rate=30:duration=2",
               "-f", "lavfi", "-i", "sine=frequency=330:sample_rate=48000:duration=2",
               "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-profile:v", "high", "-preset", "veryfast",
               "-crf", "22", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-shortest",
               "-movflags", "+faststart", "-map_metadata", "-1", str(root / "master.mp4")]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        return root / "master.mp4"

    def test_frame_zero_is_replaced_and_everything_else_is_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            master = self._master(root)
            photo = _synthetic_photo(root / "photo.jpg")
            item = {"title": "Behind the Berlin Wall?", "qa": {"story_topic": "East Berlin"}}
            tiktok, report = oneframe.prepare_tiktok_oneframe_asset(item, master, root / "oneframe", photo=photo)
            self.assertTrue(tiktok.exists())
            self.assertTrue(report["photo_mode"] == "explicit")
            verification = report["verification"]
            self.assertTrue(verification["verified"], verification["failures"])
            self.assertEqual(verification["master"]["frames"], verification["tiktok"]["frames"])
            self.assertEqual(verification["tiktok"]["frames"], 60)
            self.assertAlmostEqual(verification["master"]["duration"], verification["tiktok"]["duration"], delta=1 / 30)
            self.assertTrue(verification["audio_identical"])
            self.assertEqual(verification["cover_frames"], 1)
            self.assertAlmostEqual(verification["cover_seconds"], 0.0333, places=4)
            self.assertLess(verification["frame0_vs_cover_mad"], 14)
            self.assertLess(verification["first_live_frame_mad"], 10)
            self.assertGreater(verification["frame0_vs_master_frame0_mad"], verification["frame0_vs_cover_mad"] + 8)
            self.assertTrue((root / "oneframe" / "tiktok_oneframe_proof.jpg").exists())
            saved = json.loads((root / "oneframe" / "tiktok_oneframe_report.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["cover"]["name"], "EAST BERLIN")

    def test_two_frame_cover_is_supported_when_requested(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            master = self._master(root)
            cover = root / "cover.png"
            oneframe.render_clean_cover(_synthetic_photo(root / "photo.jpg"), "ALCATRAZ", cover)
            out = root / "two.mp4"
            oneframe.bake_oneframe_cover(master, cover, out, frames=2)
            report = oneframe.verify_oneframe(master, out, cover, frames=2)
            self.assertEqual(report["cover_frames"], 2)
            self.assertTrue(report["verified"])


if __name__ == "__main__":
    unittest.main()


class NewMiniaturePerNewVideoTests(unittest.TestCase):
    """Owner policy (2026-12-01): every NEW video gets a NEW miniature — never an older cover again."""

    def _manifest(self, root: Path, names=("a.jpg", "b.jpg")) -> dict:
        for index, name in enumerate(names):
            _synthetic_photo(root / name, seed=index + 1)
        manifest = root / "SOURCE_MANIFEST.json"
        manifest.write_text(json.dumps({"archival_images": [
            {"path": str(root / name), "source_url": f"https://commons.wikimedia.org/{name}"} for name in names
        ]}), encoding="utf-8")
        return {"qa": {"source_manifest": str(manifest)}, "history_entry": {"id": "btc:new_story"}, "title": "New Story"}

    def test_choose_photo_skips_a_real_image_already_used_by_an_older_cover(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            item = self._manifest(root)
            first, report = oneframe.choose_photo(item, None, root / "w1", mode="manifest")
            second, report2 = oneframe.choose_photo(item, None, root / "w2", mode="manifest",
                                                    exclude_photo_sha256={report["photo_sha256"]})
            self.assertNotEqual(first, second)
            self.assertNotEqual(report["photo_sha256"], report2["photo_sha256"])
            self.assertIn("photo_sha256", report)
            # both real images already used -> refuse instead of repeating one
            with self.assertRaisesRegex(RuntimeError, "no usable sourced archival photo"):
                oneframe.choose_photo(item, None, root / "w3", mode="manifest",
                                     exclude_photo_sha256={report["photo_sha256"], report2["photo_sha256"]})

    def test_prepare_moves_to_the_next_real_image_when_a_cover_would_repeat(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            item = self._manifest(root)
            video = root / "story.mp4"
            video.write_bytes(b"0" * 64)
            rendered = []

            def fake_render(photo, name, out_path, **_kwargs):
                rendered.append(Path(photo).name)
                return {"cover_path": str(out_path), "name": name,
                        "cover_sha256": "dup" if len(rendered) == 1 else "fresh"}

            with (
                mock.patch.object(oneframe, "render_clean_cover", side_effect=fake_render),
                mock.patch.object(oneframe, "bake_oneframe_cover"),
                mock.patch.object(oneframe, "verify_oneframe", return_value={"verified": True}),
                mock.patch.object(oneframe, "proof_sheet"),
            ):
                _out, report = oneframe.prepare_tiktok_oneframe_asset(
                    item, video, root / "work", verify=True, exclude_cover_sha256={"dup"})
            self.assertEqual(len(rendered), 2)
            self.assertNotEqual(rendered[0], rendered[1])                 # a different real image, not the same one
            self.assertEqual(report["cover"]["cover_sha256"], "fresh")
            self.assertEqual(report["photo_mode"], "manifest")
            self.assertTrue(report["photo_sha256"])

    def test_used_cover_hashes_and_build_tiktok_asset_forward_the_exclusions(self):
        photos, covers = story_publisher.used_cover_hashes([
            {"tiktok_cover_photo_sha256": "p1", "tiktok_cover_sha256": "c1"},
            {"id": "row-without-cover"},
            {"tiktok_cover_photo_sha256": "", "tiktok_cover_sha256": "c2"},
        ])
        self.assertEqual(photos, {"p1"})
        self.assertEqual(covers, {"c1", "c2"})
        with mock.patch.object(story_publisher, "prepare_tiktok_oneframe_asset",
                               return_value=(Path("baked.mp4"), {})) as prepare:
            story_publisher.build_tiktok_asset({"qa": {}}, Path("story.mp4"), True, photos, covers)
        self.assertEqual(prepare.call_args.kwargs["exclude_photo_sha256"], {"p1"})
        self.assertEqual(prepare.call_args.kwargs["exclude_cover_sha256"], {"c1", "c2"})
        with mock.patch.object(story_publisher, "prepare_tiktok_oneframe_asset") as prepare:
            self.assertEqual(story_publisher.build_tiktok_asset({"qa": {}}, Path("story.mp4"), False),
                             (Path("story.mp4"), None, None))
        prepare.assert_not_called()

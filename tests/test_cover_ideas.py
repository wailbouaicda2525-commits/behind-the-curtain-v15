"""Every NEW video gets a NEW cover idea generated from continuous values — never a template,
never a rotation (owner, 2026-12-01).  The identity stays: paper, RED real image, thin frame, big name."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

import cover_ideas as ci
import tiktok_oneframe_cover as oneframe
import v41_napoleon_story_publish as story_publisher

ROOT = Path(__file__).resolve().parents[1]
MEDIA_QA = {"duration_seconds": 58.0, "width": 1080, "height": 1920, "fps": 30.0, "frames": 1740}
NAMES = ("BERLIN BLOCKADE", "OPERATION GOLD", "CLOSED CITY", "PROJECT AZORIAN", "EAST BERLIN",
         "THE HOLLOW DOKEN", "S VALINDA", "STASI ARCHIVE")
CONTINUOUS_01 = ("image_source", "family", "order", "anchor", "photo_share", "split", "gap", "shape", "band", "align", "name_scale",
                 "rule", "rule_len", "rule_thick", "rule_color", "bar", "red", "tone_kind", "tone_strength", "name_color",
                 "zoom", "focus_x", "focus_y", "zoom2", "focus2_x", "focus2_y", "frame_inset", "frame_thick", "frame_color",
                 "plate", "margin_x", "ornament", "ornament_size")


def _photo(path: Path, seed: int = 5) -> Path:
    import numpy as np

    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:720, 0:1000]
    base = ((x / 1000) * 180 + 40).astype(np.uint8)
    img = np.stack([base, (base // 2), (255 - base)], axis=2).astype(np.float64)
    img += rng.normal(0, 10, size=(720, 1000, 1))
    Image.fromarray(np.clip(img, 0, 255).astype(np.uint8), "RGB").save(path, quality=95)
    return path


class IdeaGeneratorTests(unittest.TestCase):
    def test_idea_is_deterministic_and_every_value_is_continuous_in_range(self):
        a, b = ci.generate_idea("btc:berlin_blockade|abc"), ci.generate_idea("btc:berlin_blockade|abc")
        self.assertEqual(a, b)
        self.assertNotEqual(ci.generate_idea("btc:berlin_blockade|abc"), ci.generate_idea("btc:berlin_blockade|abd"))
        self.assertNotEqual(ci.generate_idea("btc:x", 0), ci.generate_idea("btc:x", 1))
        for idea in (a, b):
            for name in CONTINUOUS_01:
                self.assertTrue(0.0 <= getattr(idea, name) <= 1.0, name)
            for name in ("name_shift", "plate_dx", "plate_dy", "ornament_shift"):
                self.assertTrue(-1.0 <= getattr(idea, name) <= 1.0, name)

    def test_red_ramp_is_continuous_and_ends_on_the_palette(self):
        self.assertEqual(ci.red_color(0.0), ci.REDS[0])
        self.assertEqual(ci.red_color(0.5), ci.REDS[1])
        self.assertEqual(ci.red_color(1.0), ci.REDS[2])
        mid = ci.red_color(0.25)
        self.assertTrue(all(ci.REDS[0][i] >= mid[i] >= ci.REDS[1][i] for i in range(3)))

    def test_distance_is_zero_for_identical_ideas_and_detects_close_ones(self):
        idea = ci.generate_idea("btc:berlin_blockade")
        self.assertEqual(ci.idea_distance(idea, idea.as_dict()), 0.0)
        nudged = ci.CoverIdea(**{**idea.as_dict(), "align": min(1.0, idea.align + 0.05)})
        self.assertLess(ci.idea_distance(idea, nudged), ci.idea_distance(idea, ci.generate_idea("btc:other")))
        self.assertTrue(ci.too_close(nudged, [idea.as_dict()]))
        self.assertFalse(ci.too_close(ci.generate_idea("btc:other"), [idea.as_dict()], threshold=0.05))

    def test_every_generated_idea_respects_the_hard_geometry_rules(self):
        families = set()
        for index, name in enumerate(NAMES * 4):
            seed = f"btc:story-{index}"
            idea, layout = ci.compose_idea(seed, name)
            self.assertEqual(idea.seed, seed)
            self.assertEqual(layout.family, idea.family_name())
            families.add(layout.family)
            ci.validate_idea_layout(layout, idea)                      # idempotent: a returned layout is always valid
            for box in layout.key_boxes():                             # name + every photo piece
                left, top, right, bottom = box
                self.assertGreaterEqual(top, oneframe.GRID_SAFE_TOP, (seed, name, layout.family, box))
                self.assertLessEqual(bottom, oneframe.GRID_SAFE_BOTTOM, (seed, name, layout.family, box))
                self.assertGreaterEqual(left, 0)
                self.assertLessEqual(right, oneframe.CANVAS_W)
            for piece in layout.pieces:
                self.assertGreaterEqual(piece.box[2] - piece.box[0], piece.min_w, (seed, layout.family))
                self.assertGreaterEqual(piece.box[3] - piece.box[1], piece.min_h, (seed, layout.family))
                self.assertIn(piece.tone, {"duotone", "red-wash", "halftone"})
                self.assertIn(piece.shape, {"rect", "arch", "circle"})
            if not layout.allow_overlap:
                n = layout.name_box
                for piece in layout.pieces:
                    p = piece.box
                    self.assertFalse(n[2] > p[0] and p[2] > n[0] and n[3] > p[1] and p[3] > n[1], "name overlaps photo")
            self.assertLessEqual(len(layout.name_lines), oneframe.TITLE_MAX_LINES)
            self.assertIn(layout.ornament, set(ci.ORNAMENTS))
        self.assertGreaterEqual(len(families), 6, families)          # the vocabulary is really used, not one family

    def test_compose_never_returns_an_idea_close_to_the_recent_ones(self):
        used: list[dict] = []
        for index in range(6):
            idea, _layout = ci.compose_idea("btc:same-story", "BERLIN BLOCKADE", avoid=used)
            for previous in used:
                self.assertGreaterEqual(ci.idea_distance(idea, previous), 0.22)
            used.append(idea.as_dict())

    def test_every_family_renders_with_its_own_vocabulary(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            photo = _photo(root / "p.jpg")
            seen = set()
            for index, family in enumerate(ci.FAMILIES):
                rendered = False
                for attempt in range(80):
                    idea = ci.CoverIdea(**{**ci.generate_idea(f"btc:{family}|{attempt}").as_dict(),
                                           "family": (index + 0.01) / len(ci.FAMILIES)})
                    try:
                        layout = ci.compute_idea_layout(idea, "BERLIN BLOCKADE")
                    except ValueError:
                        continue
                    report = ci.render_idea_cover(photo, "BERLIN BLOCKADE", root / f"{family}.png", idea, layout)
                    self.assertEqual(report["family"], family)
                    self.assertEqual(report["canvas"], [1080, 1920])
                    with Image.open(root / f"{family}.png") as image:
                        self.assertEqual(image.size, (1080, 1920))
                    rendered = True
                    break
                self.assertTrue(rendered, family)
                seen.add(family)
            self.assertEqual(seen, set(ci.FAMILIES))
            self.assertEqual(set(ci.ORNAMENTS), {"none", "corner-ticks", "double-rule", "diamond", "second-plate", "stamp"})

    def test_diptych_uses_two_different_treatments_of_the_same_red(self):
        idea = ci.generate_idea("btc:diptych|tone")
        self.assertIn(idea.second_tone(), {"duotone", "red-wash", "halftone"})
        self.assertNotEqual(idea.second_tone(), idea.tone())
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            small = Image.new("RGB", (64, 64), (90, 90, 90))
            dots = ci._halftone(small, ci.red_color(0.0), 0.5)
            self.assertEqual(dots.size, (64, 64))
            colors = dots.getcolors(maxcolors=4096)
            self.assertTrue(any(c[1] == ci.PAPER for c in colors))              # paper shows between the dots
            self.assertTrue(any(c[1] == ci.red_color(0.0) for c in colors))     # and the red dots exist

    def test_compose_fails_loudly_when_every_attempt_is_excluded(self):
        blocker = ci.generate_idea("btc:blocker")
        # every candidate is forced to be the same idea -> all too close -> no valid idea
        with mock.patch.object(ci, "generate_idea", return_value=blocker):
            with self.assertRaisesRegex(ValueError, "no valid new idea"):
                ci.compose_idea("btc:anything", "BERLIN BLOCKADE", avoid=[blocker.as_dict()], attempts=3)


class IdeaRenderingTests(unittest.TestCase):
    def test_render_is_1080x1920_and_reports_the_idea(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            photo = _photo(root / "p.jpg")
            idea, layout = ci.compose_idea("btc:berlin_blockade|sha", "BERLIN BLOCKADE")
            report = ci.render_idea_cover(photo, "berlin blockade", root / "cover.png", idea, layout)
            self.assertEqual(report["name"], "BERLIN BLOCKADE")
            self.assertEqual(report["canvas"], [1080, 1920])
            self.assertEqual(report["idea"], idea.as_dict())
            self.assertIn(report["tone"], {"duotone", "red-wash", "halftone"})
            self.assertEqual(len(report["cover_sha256"]), 64)
            with Image.open(root / "cover.png") as image:
                self.assertEqual(image.size, (1080, 1920))

    def test_different_ideas_give_visually_different_covers_for_the_same_photo_and_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            photo = _photo(root / "p.jpg")
            hashes = set()
            used: list[dict] = []
            for index in range(6):
                idea, layout = ci.compose_idea(f"btc:berlin_blockade|v{index}", "BERLIN BLOCKADE", avoid=used)
                report = ci.render_idea_cover(photo, "BERLIN BLOCKADE", root / f"c{index}.png", idea, layout)
                hashes.add(report["cover_sha256"])
                used.append(idea.as_dict())
            self.assertEqual(len(hashes), 6)

    def test_zoom_focus_crop_is_deterministic_and_inside_bounds(self):
        with tempfile.TemporaryDirectory() as tmp:
            photo = _photo(Path(tmp) / "p.jpg")
            with Image.open(photo) as src:
                full = ci.zoom_focus_crop(src, 1.0, 0.3, 0.7)
                zoomed = ci.zoom_focus_crop(src, 1.6, 0.0, 0.0)
                zoomed_far = ci.zoom_focus_crop(src, 1.6, 1.0, 1.0)
            self.assertEqual(full.size, (1000, 720))
            self.assertEqual(zoomed.size, (625, 450))
            self.assertEqual(ci.zoom_focus_crop(Image.new("RGB", (10, 10)), 9.0, 5, -5).size, (10 // 2 + 1, 5 + 1))

    def test_render_clean_cover_delegates_to_the_idea_and_keeps_the_classic_poster_without_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            photo = _photo(root / "p.jpg")
            idea, layout = ci.compose_idea("btc:berlin_blockade|sha", "BERLIN BLOCKADE")
            with_idea = oneframe.render_clean_cover(photo, "BERLIN BLOCKADE", root / "idea.png", idea=idea, layout=layout)
            classic = oneframe.render_clean_cover(photo, "BERLIN BLOCKADE", root / "classic.png")
            self.assertEqual(with_idea["idea"], idea.as_dict())
            self.assertNotIn("idea", classic)
            self.assertNotEqual(with_idea["cover_sha256"], classic["cover_sha256"])

    def test_prepare_generates_one_new_idea_per_call_and_never_repeats_a_recent_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            photo = _photo(root / "a.jpg", seed=1)
            video = root / "story.mp4"
            video.write_bytes(b"0" * 64)
            manifest = root / "SOURCE_MANIFEST.json"
            manifest.write_text(json.dumps({"archival_images": [
                {"path": str(photo), "source_url": "https://commons.wikimedia.org/a.jpg"}]}), encoding="utf-8")
            item = {"qa": {"source_manifest": str(manifest)}, "history_entry": {"id": "btc:berlin_blockade"},
                    "title": "Behind the Berlin Blockade?"}
            with (
                mock.patch.object(oneframe, "bake_oneframe_cover"),
                mock.patch.object(oneframe, "verify_oneframe", return_value={"verified": True}),
                mock.patch.object(oneframe, "proof_sheet"),
            ):
                first = oneframe.prepare_tiktok_oneframe_asset(item, video, root / "w1", cover_seed="btc:berlin_blockade")[1]
                second = oneframe.prepare_tiktok_oneframe_asset(
                    item, video, root / "w2", cover_seed="btc:berlin_blockade", avoid_ideas=[first["cover"]["idea"]])[1]
            self.assertIsInstance(first["cover"]["idea"], dict)
            self.assertIsInstance(second["cover"]["idea"], dict)
            self.assertGreaterEqual(ci.idea_distance(first["cover"]["idea"], second["cover"]["idea"]), 0.22)
            self.assertNotEqual(first["cover"]["cover_sha256"], second["cover"]["cover_sha256"])
            # without a seed (CLI / legacy callers) the classic poster is kept
            with (
                mock.patch.object(oneframe, "bake_oneframe_cover"),
                mock.patch.object(oneframe, "verify_oneframe", return_value={"verified": True}),
                mock.patch.object(oneframe, "proof_sheet"),
            ):
                legacy = oneframe.prepare_tiktok_oneframe_asset(item, video, root / "w3")[1]
            self.assertNotIn("idea", legacy["cover"])

    def test_prepare_falls_back_to_the_classic_poster_if_no_idea_can_be_composed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            photo = _photo(root / "a.jpg", seed=1)
            video = root / "story.mp4"
            video.write_bytes(b"0" * 64)
            manifest = root / "SOURCE_MANIFEST.json"
            manifest.write_text(json.dumps({"archival_images": [
                {"path": str(photo), "source_url": "https://commons.wikimedia.org/a.jpg"}]}), encoding="utf-8")
            item = {"qa": {"source_manifest": str(manifest)}, "history_entry": {"id": "btc:x"}, "title": "X?"}
            import cover_ideas

            with (
                mock.patch.object(cover_ideas, "compose_idea", side_effect=ValueError("no valid new idea")),
                mock.patch.object(cover_ideas, "render_idea_cover") as render_idea,
                mock.patch.object(oneframe, "bake_oneframe_cover"),
                mock.patch.object(oneframe, "verify_oneframe", return_value={"verified": True}),
                mock.patch.object(oneframe, "proof_sheet"),
            ):
                report = oneframe.prepare_tiktok_oneframe_asset(item, video, root / "w", cover_seed="btc:x")[1]
            render_idea.assert_not_called()
            self.assertNotIn("idea", report["cover"])


class PublisherWiringTests(unittest.TestCase):
    def test_recent_ideas_and_build_tiktok_asset_forward_seed_and_ideas(self):
        ideas = [{"align": 0.1 * i, "red": 0.2} for i in range(5)]
        history = [{"id": f"r{i}", "tiktok_cover_idea": idea} for i, idea in enumerate(ideas)]
        history.insert(2, {"id": "no-idea"})
        self.assertEqual(story_publisher.recent_cover_ideas(history, 3), ideas[-3:])
        self.assertEqual(story_publisher.recent_cover_ideas([]), [])
        with mock.patch.object(story_publisher, "prepare_tiktok_oneframe_asset", return_value=(Path("b.mp4"), {})) as prepare:
            story_publisher.build_tiktok_asset({"qa": {}}, Path("story.mp4"), True, {"p"}, {"c"},
                                               cover_seed="btc:berlin_blockade", avoid_ideas=ideas[-3:])
        self.assertEqual(prepare.call_args.kwargs["cover_seed"], "btc:berlin_blockade")
        self.assertEqual(prepare.call_args.kwargs["avoid_ideas"], ideas[-3:])

    def test_publish_story_records_the_generated_idea_in_history_and_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            video = root / "story.mp4"
            video.write_bytes(b"0" * 64)
            plan = {"created": True, "item": {
                "asset_local_path": str(video), "title": "Behind the Berlin Blockade?", "caption": "caption",
                "content_id": "napoleon-vvs-story-btc-berlin_blockade-x",
                "history_entry": {"id": "btc:berlin_blockade", "title": "Behind the Berlin Blockade?"},
                "qa": {"story_topic": "Berlin Blockade", "production_system": "NAPOLEON VVS",
                       "source_manifest": str(root / "SOURCE_MANIFEST.json")},
            }}
            (root / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
            baked = root / "tiktok_oneframe" / "story-tiktok-oneframe.mp4"
            baked.parent.mkdir(parents=True, exist_ok=True)
            baked.write_bytes(b"1" * 64)
            idea = {"align": 0.42, "red": 0.7, "order": 0.1, "ornament": "diamond"}
            report = {"cover_frames": 1, "photo_sha256": "ph1",
                      "cover": {"name": "BERLIN BLOCKADE", "cover_sha256": "abc", "idea": idea, "ornament": "diamond"},
                      "verification": {"verified": True, "tiktok_asset_sha256": "def", "audio_identical": True}}
            env = {story_publisher.ONEFRAME_ENABLED_ENV: "1", story_publisher.ONEFRAME_APPROVAL_TOKEN_ENV: story_publisher.ONEFRAME_APPROVAL,
                   "SOCIAL_SLOT": "pulse-x", "NAPOLEON_VVS_LOCAL_DATE": "2026-12-01", "NAPOLEON_MIN_PUBLISH_INTERVAL_HOURS": "0"}
            previous = {"tiktok_cover_idea": {"align": 0.9, "red": 0.1}}
            with (
                mock.patch.dict(os.environ, env, clear=False),
                mock.patch.object(story_publisher, "assert_authorized"),
                mock.patch.object(story_publisher, "validate_plan", return_value=(plan["item"], video, MEDIA_QA)),
                mock.patch.object(story_publisher, "find_btc_tiktok_channel", return_value=("channel-1", "@behindthecurtain")),
                mock.patch.object(story_publisher, "prepare_tiktok_oneframe_asset", return_value=(baked, report)) as prepare,
                mock.patch.object(story_publisher, "publish_to_buffer", return_value={"post_id": "post-1", "status": "sending", "due_at": "x", "public_asset_url": "u"}),
                mock.patch.object(story_publisher, "_wait_buffer_sent", return_value={"status": "sent", "externalLink": "https://tiktok.com/v/1"}),
                mock.patch.object(story_publisher, "fb_is_configured", return_value=True),
                mock.patch.object(story_publisher, "upload_fb_reel", return_value="fb-1"),
            ):
                history_path, receipt_path = root / "history.json", root / "receipt.json"
                history_path.write_text(json.dumps([{"id": "btc:old", "accepted_at_utc": "2026-11-01T10:00:00Z", **previous}]), encoding="utf-8")
                self.assertEqual(story_publisher.publish_story(root / "plan.json", story_publisher.CONFIRM, True,
                                                               history_path, receipt_path), 0)
            self.assertEqual(prepare.call_args.kwargs["cover_seed"], "btc:berlin_blockade")
            self.assertEqual(prepare.call_args.kwargs["avoid_ideas"], [previous["tiktok_cover_idea"]])
            self.assertFalse(prepare.call_args.kwargs["ai_images"])                 # the AI switch is off by default
            row = json.loads(history_path.read_text(encoding="utf-8"))[-1]
            self.assertEqual(row["tiktok_cover_idea"], idea)
            self.assertEqual(row["tiktok_cover_image_source"], "archival")
            self.assertEqual(row["youtube_status"], "disabled")
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            self.assertEqual(receipt["tiktok_cover"]["idea"], idea)
            self.assertEqual(set(receipt["platform_specs"]), {"tiktok", "facebook_reels"})
            self.assertEqual(receipt["platform_specs"]["tiktok"]["width"], 1080)

    def test_publish_story_sends_the_same_master_to_youtube_shorts_with_its_official_thumbnail(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            video = root / "story.mp4"
            video.write_bytes(b"0" * 64)
            plan = {"created": True, "item": {
                "asset_local_path": str(video), "title": "Behind the Berlin Blockade?", "caption": "caption",
                "content_id": "napoleon-vvs-story-btc-berlin_blockade-yt",
                "history_entry": {"id": "btc:berlin_blockade", "title": "Behind the Berlin Blockade?"},
                "qa": {"story_topic": "Berlin Blockade", "production_system": "NAPOLEON VVS",
                       "source_manifest": str(root / "SOURCE_MANIFEST.json")},
            }}
            (root / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
            baked = root / "tiktok_oneframe" / "story-tiktok-oneframe.mp4"
            baked.parent.mkdir(parents=True, exist_ok=True)
            baked.write_bytes(b"1" * 64)
            ai_photo = root / "ai" / "cover_ai.jpg"
            ai_photo.parent.mkdir(parents=True, exist_ok=True)
            Image.new("L", (768, 1280), 70).save(ai_photo, "JPEG")
            idea = {"align": 0.42, "red": 0.7, "order": 0.1, "image_source": 0.9}
            report = {"cover_frames": 1, "photo_mode": "ai", "photo_path": str(ai_photo), "ai_engine": "gemini",
                      "photo_sha256": "ph-ai",
                      "cover": {"name": "BERLIN BLOCKADE", "cover_sha256": "abc", "idea": idea, "ornament": "diamond"},
                      "verification": {"verified": True, "tiktok_asset_sha256": "def", "audio_identical": True}}
            env = {story_publisher.ONEFRAME_ENABLED_ENV: "1", story_publisher.ONEFRAME_APPROVAL_TOKEN_ENV: story_publisher.ONEFRAME_APPROVAL,
                   story_publisher.YOUTUBE_ENABLED_ENV: "1", story_publisher.YOUTUBE_TOKEN_ENV: story_publisher.YOUTUBE_APPROVAL,
                   story_publisher.COVER_AI_ENABLED_ENV: "1", story_publisher.COVER_AI_TOKEN_ENV: story_publisher.COVER_AI_APPROVAL,
                   "SOCIAL_SLOT": "pulse-x", "NAPOLEON_VVS_LOCAL_DATE": "2026-12-01", "NAPOLEON_MIN_PUBLISH_INTERVAL_HOURS": "0"}
            thumbnail = root / "tiktok_oneframe" / story_publisher.YOUTUBE_THUMBNAIL_NAME
            thumbnail.write_bytes(b"2" * 64)

            def run(upload):
                with (
                    mock.patch.dict(os.environ, env, clear=False),
                    mock.patch.object(story_publisher, "assert_authorized"),
                    mock.patch.object(story_publisher, "validate_plan", return_value=(plan["item"], video, MEDIA_QA)),
                    mock.patch.object(story_publisher, "find_btc_tiktok_channel", return_value=("channel-1", "@behindthecurtain")),
                    mock.patch.object(story_publisher, "prepare_tiktok_oneframe_asset", return_value=(baked, report)) as prepare,
                    mock.patch.object(story_publisher, "publish_to_buffer", return_value={"post_id": "post-1", "status": "sending", "due_at": "x", "public_asset_url": "u"}),
                    mock.patch.object(story_publisher, "_wait_buffer_sent", return_value={"status": "sent", "externalLink": "https://tiktok.com/v/1"}),
                    mock.patch.object(story_publisher, "fb_is_configured", return_value=True),
                    mock.patch.object(story_publisher, "upload_fb_reel", return_value="fb-1"),
                    mock.patch.object(story_publisher, "render_youtube_thumbnail", return_value=thumbnail) as render_thumb,
                    mock.patch.object(story_publisher, "publish_youtube_short", side_effect=upload) as publish_yt,
                ):
                    history_path, receipt_path = root / "history.json", root / "receipt.json"
                    history_path.write_text("[]", encoding="utf-8")
                    code = story_publisher.publish_story(root / "plan.json", story_publisher.CONFIRM, True, history_path, receipt_path)
                row = json.loads(history_path.read_text(encoding="utf-8"))[-1]
                receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
                return code, prepare, render_thumb, publish_yt, row, receipt

            # published: same master, official thumbnail rendered from the SAME idea and image
            code, prepare, render_thumb, publish_yt, row, receipt = run(
                lambda item, video, thumb: {"youtube_video_id": "yt1", "youtube_url": "https://www.youtube.com/shorts/yt1",
                                            "youtube_thumbnail": str(thumb), "youtube_thumbnail_set": True})
            self.assertEqual(code, 0)
            self.assertTrue(prepare.call_args.kwargs["ai_images"])                 # "add AI, keep the method" is armed
            render_thumb.assert_called_once()
            self.assertEqual(render_thumb.call_args.args[0], report)
            self.assertEqual(publish_yt.call_args.args[1], video)                   # the untouched master
            self.assertEqual(publish_yt.call_args.args[2], thumbnail)
            self.assertEqual(row["youtube_status"], "published")
            self.assertEqual(row["youtube_video_id"], "yt1")
            self.assertIn("youtube_shorts", row["platforms"])
            self.assertEqual(row["tiktok_cover_image_source"], "ai")
            self.assertEqual(receipt["youtube_short"]["youtube_video_id"], "yt1")
            self.assertEqual(set(receipt["platform_specs"]), {"tiktok", "facebook_reels", "youtube_shorts"})
            self.assertEqual(receipt["platform_specs"]["youtube_shorts"]["width"], 1080)
            self.assertEqual(receipt["cover_image_source"], "ai")
            self.assertEqual(receipt["cover_ai_engine"], "gemini")

            # a YouTube failure never touches the live TikTok/Facebook story
            code, prepare, render_thumb, publish_yt, row, receipt = run(RuntimeError("quotaExceeded"))
            self.assertEqual(code, 0)
            self.assertEqual(row["buffer_post_id"], "post-1")
            self.assertEqual(row["facebook_status"], "published")
            self.assertEqual(row["youtube_status"], "skipped_quota_exceeded")
            self.assertIn("quotaExceeded", row["youtube_error"])
            self.assertEqual(receipt["youtube_short"], None)
            self.assertNotIn("youtube_shorts", row["platforms"])


if __name__ == "__main__":
    unittest.main()

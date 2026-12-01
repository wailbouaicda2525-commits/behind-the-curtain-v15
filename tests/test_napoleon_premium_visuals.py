import datetime as dt
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

import cv2
import numpy as np
from PIL import Image

import v41_napoleon_longform_renderer as renderer
import v41_napoleon_visual_director as director


def make_words(count=126, step=0.34):
    words = []
    for i in range(count):
        text = f"word{i}"
        if (i + 1) % 12 == 0:
            text += "."
        words.append({"w": text, "s": i * step, "e": i * step + 0.23})
    return words


def sample_ev(image_path):
    return {
        "wiki_title": "Cuban Missile Crisis",
        "title": "Cuban Missile Crisis",
        "year": 1962,
        "location": "CUBA",
        "lat": 21.5,
        "lon": -79.5,
        "chapter_index": 0,
        "images": [str(image_path)],
        "image_records": [{
            "path": str(image_path), "source_url": "https://example.com/kennedy.jpg",
            "tag": "President Kennedy archive", "is_archival": True, "exact_story": True,
        }],
        "map_local": {"path": str(image_path), "px": 400, "py": 300, "w": 800, "h": 600},
    }


def sample_script():
    return {
        "chapter_title": "Thirteen days on the brink",
        "narration": "President Kennedy received the secret telegram. The border map showed thirteen million people.",
        "newspaper_headline": "THE SECRET CABLE ARRIVES",
        "polaroid_caption": "VERIFIED ARCHIVE / OCTOBER 1962",
        "forensic_header": "CUBAN MISSILE CRISIS",
        "forensic_lines": ["14 OCTOBER 1962", "THE FIRST PHOTOGRAPHS", "WASHINGTON RESPONDS"],
        "split_left_label": "WASHINGTON",
        "split_right_label": "MOSCOW",
        "climax_stat_label": "THE VERIFIED RECORD",
        "climax_stat_big": "13 DAYS",
        "climax_stat_sub": "THE WORLD ON THE BRINK",
    }


class NarrationVisualDirectorTests(unittest.TestCase):
    def test_beats_follow_sentence_boundaries_and_cover_chapter(self):
        words = make_words()
        beats = director.build_narration_beats(sample_script(), words, 43.0, 46.0, 2.0)
        self.assertGreaterEqual(len(beats), 3)
        self.assertEqual(beats[0]["start"], 0.0)
        self.assertEqual(beats[-1]["end"], 46.0)
        self.assertTrue(all(a["end"] <= b["start"] + 0.001 for a, b in zip(beats, beats[1:])))
        self.assertTrue(all(beat["narration_text"] for beat in beats))
        typical = [beat["end"] - beat["start"] for beat in beats[:-1]]
        self.assertTrue(all(7.0 <= duration <= 20.0 for duration in typical), typical)

    def test_semantic_layout_and_queries_change_with_narration(self):
        ev = {"wiki_title": "Cuban Missile Crisis", "year": 1962, "location": "CUBA"}
        script = sample_script()
        document = director.analyze_beat({"narration_text": "The secret telegram arrived at the White House."}, ev, script)
        location = director.analyze_beat({"narration_text": "The border map showed the island and the coast."}, ev, script)
        data = director.analyze_beat({"narration_text": "The operation involved 13 million people."}, ev, script)
        self.assertEqual(document["layout"], "document")
        self.assertEqual(location["layout"], "map")
        self.assertEqual(data["layout"], "data")
        self.assertEqual(data["stat"], "13 million")
        self.assertNotEqual(document["queries"], location["queries"])
        self.assertTrue(all(query for query in document["queries"]))

    def test_source_films_target_thirty_percent_and_are_distributed(self):
        beats = [
            {"index": i, "start": i * 12.0, "end": (i + 1) * 12.0,
             "narration_text": f"The soldiers crossed with tank unit {i}."}
            for i in range(10)
        ]
        film_calls = []

        def film(query, out_dir, used_urls):
            film_calls.append(query)
            uid = len(film_calls)
            return {"path": f"/tmp/film-{uid}.mp4", "media_type": "video", "source_url": f"https://example.com/f{uid}"}

        def photo(query, out_dir, used_urls):
            uid = len(film_calls)
            return {"path": f"/tmp/photo-{uid}-{len(query)}.jpg", "media_type": "photo", "source_url": f"https://example.com/p{uid}-{len(query)}"}

        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(director, "build_narration_beats", return_value=beats), \
                mock.patch.object(director, "fetch_commons_video", side_effect=film), \
                mock.patch.object(director, "fetch_commons_asset", side_effect=photo):
            ev = {"wiki_title": "Test Campaign", "year": 1944, "chapter_index": 0, "images": []}
            plan = director.prepare_visual_beats(ev, sample_script(), [], 118.0, 120.0, 2.0, [], tmp, allow_network=True)
            manifest = json.loads((Path(tmp) / "visual_plan.json").read_text())
        videos = [i for i, beat in enumerate(plan) if beat["primary"]["media_type"] == "video"]
        self.assertEqual(len(videos), 3)
        self.assertEqual(len(film_calls), 3)
        self.assertGreater(max(videos), 5)
        self.assertEqual(manifest["source_film_target_ratio"], 0.30)
        self.assertEqual(manifest["source_film_actual_beats"], 3)

    def test_offline_plan_uses_relevant_existing_archive_and_saves_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            image_path = Path(tmp) / "archive.jpg"
            Image.new("RGB", (1000, 700), (90, 70, 50)).save(image_path)
            ev = sample_ev(image_path)
            words = [
                {"w": "President", "s": 0.0, "e": 0.3}, {"w": "Kennedy", "s": 0.35, "e": 0.7},
                {"w": "spoke.", "s": 0.75, "e": 1.1},
            ]
            with mock.patch.object(director, "fetch_commons_asset", side_effect=AssertionError("network must stay off")):
                plan = director.prepare_visual_beats(
                    ev, sample_script(), words, 12.0, 15.0, 2.0, [], tmp, allow_network=False,
                )
            self.assertTrue(plan)
            self.assertEqual(plan[0]["primary"]["path"], str(image_path))
            manifest = json.loads((Path(tmp) / "visual_plan.json").read_text())
            self.assertEqual(manifest["system"], "V41 NAPOLEON PREMIUM")
            self.assertFalse(manifest["dynamic_media"])
            self.assertIn("primary", manifest["beats"][0])


class RuntimePolicyTests(unittest.TestCase):
    def test_adaptive_chapters_fit_ten_to_sixty_minute_runtime_budgets(self):
        from v41_napoleon_longform import compute_adaptive_chapters
        from v41_napoleon_runtime import RuntimeBudgetError

        deep_sections = [(f"Section {i}", "x" * 4000) for i in range(18)]
        self.assertEqual(compute_adaptive_chapters(deep_sections), 44)
        self.assertEqual(compute_adaptive_chapters(deep_sections, forced_chapters=44), 44)
        with self.assertRaises(RuntimeBudgetError):
            compute_adaptive_chapters(deep_sections, forced_chapters=28)
        with self.assertRaises(RuntimeBudgetError):
            compute_adaptive_chapters(deep_sections, forced_chapters=3)
        workflow = (Path(__file__).resolve().parents[1] / ".github/workflows/longform_doc_every_2days.yml").read_text()
        self.assertIn("10–60 min", workflow)
        self.assertIn("target_minutes", workflow)
        self.assertNotIn("7–21 chapters", workflow)
        self.assertIn('- cron: "0 8 * * *"', workflow)
        self.assertNotIn("1-31/2", workflow)

    def test_native_daily_slot_is_twenty_hundred_us_eastern(self):
        from v41_youtube_longform_uploader import next_20_eastern

        now = dt.datetime(2026, 12, 1, 8, 0, tzinfo=dt.timezone.utc)
        due = next_20_eastern(now)
        self.assertEqual(due.isoformat(), "2026-12-02T01:00:00+00:00")
        self.assertEqual(due.astimezone(ZoneInfo("America/New_York")).hour, 20)


class PremiumRendererTests(unittest.TestCase):
    def setUp(self):
        yy, xx = np.mgrid[0:900, 0:1400]
        self.photo = np.stack([
            (35 + xx * 0.08) % 255,
            (45 + yy * 0.10) % 255,
            (50 + (xx + yy) * 0.06) % 255,
        ], axis=-1).astype(np.uint8)
        cv2.circle(self.photo, (760, 340), 150, (90, 110, 140), -1)
        self.ev = {"year": 1962, "location": "CUBA", "lat": 21.5, "lon": -79.5, "chapter_index": 0}
        self.script = sample_script()

    def test_every_editorial_layout_renders_a_valid_1080p_frame(self):
        for index, layout in enumerate(("archive", "editorial", "portrait", "document", "split", "data", "map")):
            with self.subTest(layout=layout):
                info = {"path": "memory", "source": "Wikimedia Commons", "contextual": True, "media_type": "photo"}
                if layout == "map":
                    info = {"path": "memory", "source": "Esri World Imagery", "media_type": "map", "px": 700, "py": 450}
                scene = {
                    "index": index, "layout": layout, "start": 0.0, "end": 12.0,
                    "entities": ["President Kennedy", "Nikita Khrushchev"], "years": ["1962"],
                    "stat": "13 million", "seed": index, "primary": info,
                    "secondary": {"path": "memory-2", "media_type": "photo"},
                }
                base = renderer._scene_base(scene, self.photo, self.photo[::-1], 0.4)
                overlay = renderer._scene_overlay(scene, self.ev, self.script)
                chrome = renderer._chrome_overlay(scene, self.ev, self.script)
                frame = renderer._alpha_comp_bgra(base, overlay)
                frame = renderer._alpha_comp_bgra(frame, chrome)
                frame = renderer._finish_frame(frame, np.random.default_rng(index))
                self.assertEqual(frame.shape, (1080, 1920, 3))
                self.assertEqual(frame.dtype, np.uint8)
                self.assertGreater(float(frame.std()), 5.0)

    def test_captions_keep_sentence_case_and_word_timing(self):
        words = [{"w": "President", "s": 0.0, "e": 0.4}, {"w": "Kennedy.", "s": 0.45, "e": 0.9}]
        captions = renderer.CaptionCache(words, speech_off=2.0)
        self.assertIsNone(captions.active(1.0)[0])
        overlay, active = captions.active(2.2)
        self.assertTrue(active)
        self.assertIsNotNone(overlay)
        self.assertEqual(captions.cues[0]["words"][0]["text"], "President")

    def test_exact_phrase_cues_do_not_simulate_word_timing(self):
        cues = [{"start": 2.0, "end": 5.4, "text": "One front door opens onto several families."}]
        captions = renderer.CaptionCache([], exact_cues=cues)
        self.assertIsNone(captions.active(1.99)[0])
        overlay, active = captions.active(2.0)
        self.assertTrue(active)
        self.assertIsNotNone(overlay)
        self.assertEqual(captions.cues[0]["end"], 5.4)
        self.assertIsNone(captions.active(5.41)[0])
        # Exact phrase mode deliberately avoids a guessed gold word highlight.
        self.assertIn((0, -1), captions.cache)

    def test_real_archive_editorial_thumbnail(self):
        with tempfile.TemporaryDirectory() as tmp:
            hero = Path(tmp) / "hero.jpg"
            out = Path(tmp) / "thumb.jpg"
            cv2.imwrite(str(hero), self.photo)
            renderer.generate_v41_napoleon_premium_thumbnail(
                str(hero), None, "BEHIND THE CURTAIN", "THIRTEEN DAYS", "ON THE BRINK",
                "CIA ARCHIVE", str(out), center_pill="1962", teaser="THE COMPLETE VERIFIED RECORD",
            )
            with Image.open(out) as image:
                self.assertEqual(image.size, (1280, 720))
            self.assertGreater(out.stat().st_size, 20_000)


if __name__ == "__main__":
    unittest.main()

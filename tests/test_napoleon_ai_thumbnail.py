import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image

import v41_napoleon_ai_thumbnail as ai_thumbnail


class NapoleonAIThumbnailTests(unittest.TestCase):
    def test_apartment_cover_uses_unique_architectural_cutaway_direction(self):
        first = ai_thumbnail.choose_napoleon_ai_art_direction(
            "doc:communal_apartment", "Inside a Soviet Communal Apartment", "SOVIET UNION", "1945–1980"
        )
        second = ai_thumbnail.choose_napoleon_ai_art_direction(
            "doc:communal_apartment", "Inside a Soviet Communal Apartment", "SOVIET UNION", "1945–1980"
        )
        self.assertEqual(first, second)
        self.assertIn("cutaway", first.lower())
        self.assertTrue(any(term in first.lower() for term in ("kommunalka", "communal", "shared kitchen")))

    def test_ai_failure_is_fail_closed_with_no_stock_fallback(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(
            ai_thumbnail, "generate_idea1_keyart_gemini", return_value=None
        ) as generator:
            with self.assertRaisesRegex(RuntimeError, "AI THUMBNAIL REQUIRED"):
                ai_thumbnail.generate_napoleon_ai_thumbnail(
                    "doc:communal_apartment", "Inside the Kommunalka", "Behind The Curtain",
                    "INSIDE SOVIET", "HOMES", Path(tmp) / "cover.jpg",
                    location="SOVIET UNION", year="1945–1980",
                )
            self.assertFalse(Path(tmp, "cover.jpg").exists())
            self.assertFalse(generator.call_args.kwargs["allow_stock_fallback"])

    def test_generated_keyart_becomes_a_unique_1280x720_top_bar_cover(self):
        yy, xx = np.mgrid[0:900, 0:1600]
        pixels = np.stack([
            (25 + xx * 0.10) % 255,
            (65 + yy * 0.08) % 255,
            (90 + (xx + yy) * 0.06) % 255,
        ], axis=-1).astype(np.uint8)

        def fake_generator(prompt, brand, out_path, **kwargs):
            self.assertIn("Kommunalka", prompt)
            self.assertFalse(kwargs["allow_stock_fallback"])
            Image.fromarray(pixels, "RGB").save(out_path, "JPEG", quality=94)
            return Path(out_path)

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(
            ai_thumbnail, "generate_idea1_keyart_gemini", side_effect=fake_generator
        ):
            out = Path(tmp) / "cover.jpg"
            receipt = ai_thumbnail.generate_napoleon_ai_thumbnail(
                "doc:communal_apartment", "Inside the Kommunalka", "Behind The Curtain",
                "INSIDE SOVIET", "HOMES", out, location="SOVIET UNION", year="1945–1980",
            )
            with Image.open(out) as cover:
                self.assertEqual(cover.size, (1280, 720))
            metadata = json.loads(Path(receipt["thumbnail_path"]).with_name(
                "v41_napoleon_16x9_ai_thumbnail.json"
            ).read_text())
            self.assertTrue(metadata["ai_generated"])
            self.assertFalse(metadata["stock_fallback"])
            self.assertFalse(metadata["inside_video_ai_reconstruction"])
            self.assertEqual(metadata["headline_white"], "INSIDE SOVIET")
            self.assertEqual(metadata["headline_red"], "HOMES")
            self.assertEqual(len(metadata["thumbnail_sha256"]), 64)


if __name__ == "__main__":
    unittest.main()

import math
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock
import wave

import imageio_ffmpeg

from v41_napoleon_runtime import (
    RuntimeBudgetError,
    allocate_frames,
    atempo_chain,
    build_runtime_budget,
    conform_audio_to_wav,
    require_safe_tempo,
    validate_script_word_budget,
    wav_duration,
)


class RuntimeBudgetTests(unittest.TestCase):
    def test_ten_seventeen_thirty_and_sixty_minute_budgets_are_exact(self):
        expected_chapters = {600: 7, 1029: 12, 1800: 22, 3600: 44}
        for seconds, chapter_count in expected_chapters.items():
            with self.subTest(seconds=seconds):
                budget = build_runtime_budget([], target_seconds=seconds)
                self.assertEqual(budget["chapter_count"], chapter_count)
                self.assertEqual(sum(row["target_frames"] for row in budget["chapters"]), seconds * 24)
                self.assertAlmostEqual(sum(row["target_seconds"] for row in budget["chapters"]), seconds, places=5)
                self.assertTrue(all(60 <= row["target_seconds"] <= 105 for row in budget["chapters"]))
                self.assertTrue(all(row["word_minimum"] < row["word_target"] < row["word_maximum"] for row in budget["chapters"]))

    def test_requested_runtime_outside_ten_to_sixty_minutes_is_rejected(self):
        for seconds in (599, 3601, 0, -10):
            with self.subTest(seconds=seconds), self.assertRaises(RuntimeBudgetError):
                build_runtime_budget([], target_seconds=seconds)

    def test_forced_chapter_count_must_fit_runtime(self):
        self.assertEqual(build_runtime_budget([], forced_chapters=44, target_seconds=3600)["chapter_count"], 44)
        for count in (3, 7, 28, 49):
            with self.subTest(count=count), self.assertRaises(RuntimeBudgetError):
                build_runtime_budget([], forced_chapters=count, target_seconds=3600)

    def test_frame_allocation_has_no_rounding_drift(self):
        frames = allocate_frames(1029, 12)
        self.assertEqual(sum(frames), 1029 * 24)
        self.assertLessEqual(max(frames) - min(frames), 1)

    def test_script_word_budget_is_enforced_before_narration(self):
        budget = build_runtime_budget([], target_seconds=600)
        script = {"chapters": [{"narration": "word " * row["word_target"]} for row in budget["chapters"]]}
        validate_script_word_budget(script, budget)
        self.assertAlmostEqual(sum(ch["target_seconds"] for ch in script["chapters"]), 600, places=5)
        script["chapters"][0]["narration"] = "too short"
        with self.assertRaises(RuntimeBudgetError):
            validate_script_word_budget(script, budget)

    def test_tempo_adjustment_is_bounded(self):
        require_safe_tempo(0.94)
        require_safe_tempo(1.06)
        for tempo in (0.939, 1.061):
            with self.subTest(tempo=tempo), self.assertRaises(RuntimeBudgetError):
                require_safe_tempo(tempo)
        self.assertEqual(atempo_chain(1.04), "atempo=1.040000000")
        self.assertEqual(atempo_chain(2.5), "atempo=2.000000000,atempo=1.250000000")

    def test_measured_audio_conformance_returns_real_wav_duration(self):
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source.wav"
            output = Path(tmp) / "conformed.wav"
            subprocess.run([
                ffmpeg, "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=220:duration=2:sample_rate=48000",
                "-ac", "1", "-c:a", "pcm_s16le", str(source),
            ], check=True)
            self.assertAlmostEqual(wav_duration(source), 2.0, places=3)
            duration = conform_audio_to_wav(ffmpeg, source, output, 1.04)
            self.assertAlmostEqual(duration, 2.0 / 1.04, delta=0.03)
            with wave.open(str(output), "rb") as handle:
                self.assertEqual(handle.getframerate(), 48000)
                self.assertEqual(handle.getnchannels(), 1)

    def test_chapter_job_scales_words_and_audio_to_the_same_frame_budget(self):
        from v41_napoleon_longform import _render_chapter_v20_job

        chapter = {"chapter_title": "Measured chapter", "narration": "word " * 170, "target_seconds": 80.0}
        captured = {}

        def conform(_ffmpeg, _source, _output, tempo):
            captured["tempo"] = tempo
            return 76.8

        def prepare(_ev, _script, words, voice_dur, total_dur, *_args, **_kwargs):
            captured["words"] = words
            captured["voice_dur"] = voice_dur
            captured["total_dur"] = total_dur
            return [{"start": 0.0, "end": total_dur, "primary": {}, "narration_text": "measured"}]

        def render(_ev, _script, voice_dur, words, _audio, _out, **kwargs):
            captured["render_voice_dur"] = voice_dur
            captured["render_words"] = words
            captured["show_midroll_ad"] = kwargs["show_midroll_ad"]
            return 80.0

        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch("v41_napoleon_longform.synthesize_voice_v15", return_value=(80.0, [{"w": "word", "s": 0.0, "e": 80.0}])), \
                mock.patch("v41_napoleon_longform.conform_audio_to_wav", side_effect=conform), \
                mock.patch("v41_napoleon_longform.prepare_visual_beats", side_effect=prepare), \
                mock.patch("v41_napoleon_longform.mix_cinema_audio_v15", return_value=([], [])), \
                mock.patch("v41_napoleon_longform.render_v41_napoleon_longform_chapter", side_effect=render):
            result = _render_chapter_v20_job((0, 2, chapter, {"year": 1962}, [], {"voice": "test"}, tmp))

        self.assertAlmostEqual(captured["tempo"], 80.0 / 76.8)
        self.assertEqual(captured["voice_dur"], 76.8)
        self.assertEqual(captured["render_voice_dur"], 76.8)
        self.assertEqual(captured["total_dur"], 80.0)
        self.assertAlmostEqual(captured["words"][0]["e"], 76.8)
        self.assertAlmostEqual(captured["render_words"][0]["e"], 76.8)
        self.assertFalse(captured["show_midroll_ad"])
        self.assertEqual(result[5]["chapter_seconds"], 80.0)

    def test_production_entrypoint_has_master_probe_and_no_book_midroll(self):
        source = (Path(__file__).resolve().parents[1] / "v41_napoleon_longform.py").read_text()
        self.assertIn("master_probe_verified", source)
        self.assertIn("Publication blocked", source)
        self.assertIn("show_banner = False", source)
        self.assertNotIn("midroll_book_ad", source)
        self.assertNotIn("render_v41_napoleon_book_interstitial(", source)


if __name__ == "__main__":
    unittest.main()

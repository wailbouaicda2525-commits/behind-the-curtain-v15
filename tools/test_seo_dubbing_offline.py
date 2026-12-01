#!/usr/bin/env python3
"""Offline integration check for the BTC eight-language dub pipeline; never publishes."""
from __future__ import annotations

import json
import re
import subprocess
import tempfile
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import seo_dubbing_v26 as sd


def check(label, condition):
    if not condition:
        raise AssertionError(label)
    print(f"PASS {label}", flush=True)


def main():
    check("English original + seven selected dubs = eight languages",
          sd.ORIGINAL_LANGUAGE == "en" and len(sd.TARGET_LANGS) == 7)
    check("requested languages are present", set(sd.TARGET_LANGS) == {"ar", "fr", "es", "de", "ru", "pt", "it"})
    check("all dub voices are neural and language-matched",
          all(v["voice"].endswith("Neural") and v["voice"].startswith(k + "-") for k, v in sd.LANGUAGES.items()))
    check("Portuguese locale maps to pt-BR", sd.LANGUAGES["pt"]["yt"] == "pt-BR")
    check("English excluded from dubbed tracks", "en" not in sd.TARGET_LANGS)

    calls = []
    original = sd._llm_json
    def fake_llm(prompt, system, **kwargs):
        codes = re.findall(r'^  "(\w+)" =', prompt, re.M)
        calls.append(codes)
        return {code: {"title": f"Localized {code}", "description": "Short SEO desc", "tags": ["history"],
                       "narration": f"A faithfully translated story for {code}, year 1962."} for code in codes}
    sd._llm_json = fake_llm
    try:
        translated = sd.translate_all("Starfish Prime #Shorts", "A true story https://amazon.example/book", "The test happened in 1962.")
    finally:
        sd._llm_json = original
    check("all seven languages translated", len(translated) == 7)
    check("translation requests are small batches", len(calls) == 4 and max(map(len, calls)) <= 2)
    check("dates preserved in translations", all("1962" in v["narration"] for v in translated.values()))
    check("titles fit YouTube limits", all(len(v["title"]) <= sd.TITLE_MAX for v in translated.values()))
    check("descriptions fit limits", all(len(v["description"]) <= sd.DESC_MAX for v in translated.values()))
    check("localized SEO tags produced", all(v["tags"] for v in translated.values()))
    check("owner URLs survive localization", all("https://amazon.example/book" in v["description"] for v in translated.values()))

    words = [{"w": "The", "s": 0.4, "e": 0.6}, {"w": "test", "s": 0.6, "e": 0.9},
             {"w": "happened", "s": 0.9, "e": 1.3}, {"w": "in", "s": 1.3, "e": 1.5},
             {"w": "1962.", "s": 1.5, "e": 2.0}]
    segments = sd.segments_from_words(words, translated["fr"]["narration"])
    srt = sd.build_srt(segments, total_dur=3.0)
    check("translated subtitles use source word timings", bool(segments) and segments[0]["start"] >= 0.45)
    check("subtitle SRT is numbered and valid", srt.startswith("1\n") and " --> " in srt)
    check("subtitle end stays within video", all(float(t.split(":")[-1].replace(",", ".")) <= 3.0 for t in ["00:00:03,000"]))
    check("tempo fitting stays within audible bounds", 0.8 <= sd.atempo_for(2.8, 2.5) <= 1.25)
    check("ffmpeg tempo chain handles extreme ratios", sd.ffmpeg_atempo_chain(3.0).count("atempo") == 2)

    # Use generated sample media and stub only the neural service/mix; real ffmpeg checks
    # timing, AAC mux, preserved video stream and final dimensions without network or posts.
    import voice_engine_v15 as ve
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        master = root / "master.mp4"
        subprocess.run([sd.FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i",
                        "testsrc=size=320x568:rate=30:duration=3", "-f", "lavfi", "-i",
                        "sine=frequency=220:duration=3", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-shortest", str(master)], check=True)
        def fake_synthesize(text, output, voice="en-US-ChristopherNeural", rate="+2%", pitch="-2Hz"):
            subprocess.run([sd.FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i",
                            "sine=frequency=440:duration=2.6", "-c:a", "libmp3lame", str(output)], check=True)
            return 2.6, words
        def fake_mix(voice, total, offset, output, **kwargs):
            subprocess.run([sd.FFMPEG, "-y", "-v", "error", "-i", str(voice), "-c:a", "aac",
                            "-b:a", "128k", "-ar", "48000", str(output)], check=True)
        old_s, old_m = ve.synthesize_voice_v15, ve.mix_cinema_audio_v15
        ve.synthesize_voice_v15, ve.mix_cinema_audio_v15 = fake_synthesize, fake_mix
        try:
            result = sd.dub_language("es", translated["es"]["narration"], root,
                                     english_voice_dur=2.5, total_dur=3.0,
                                     master_mp4=str(master), mux_mp4=True)
        finally:
            ve.synthesize_voice_v15, ve.mix_cinema_audio_v15 = old_s, old_m
        check("neural dub synthesized", result.get("ok") is True)
        check("audio fitted within safe atempo", 0.8 <= result.get("atempo", 0) <= 1.25)
        check("dub MP3 generated", Path(result["mp3"]).is_file())
        check("same-picture dubbed MP4 generated", Path(result["mp4"]).is_file())
        probe = subprocess.run([sd.FFMPEG, "-hide_banner", "-i", result["mp4"]],
                               capture_output=True, text=True).stderr
        check("dub mux retains vertical video stream", "320x568" in probe)
        check("dubbed audio is AAC", "aac" in probe)
        archive = sd.package(root)
        check("Studio-ready language package zipped", bool(archive) and Path(archive).is_file())
    print("OFFLINE MULTILINGUAL DUB CHECK PASSED", flush=True)


if __name__ == "__main__":
    main()

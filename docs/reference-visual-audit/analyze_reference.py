#!/usr/bin/env python3
"""Align the reference's auto-captions to the five-second visual samples."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import statistics

WORD_PATTERN = re.compile(r"([^<\n]+)<(\d{2}):(\d{2}):(\d{2}\.\d{3})>")


def clean_word(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def parse_ebur128(text: str) -> dict:
    summaries = text.split("Summary:")
    summary = summaries[-1].strip() if summaries else ""
    patterns = {
        "integrated_lufs": r"\bI:\s*(-?\d+(?:\.\d+)?)\s+LUFS",
        "loudness_range_lu": r"\bLRA:\s*(-?\d+(?:\.\d+)?)\s+LU",
        "true_peak_dbfs": r"\bPeak:\s*(-?\d+(?:\.\d+)?)\s+dBFS",
    }
    result = {"ebur128_summary": summary}
    for key, pattern in patterns.items():
        match = re.search(pattern, summary)
        result[key] = float(match.group(1)) if match else None
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--vtt", required=True, type=Path)
    parser.add_argument("--audio-log", required=True, type=Path)
    parser.add_argument("--visual-metrics", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    vtt = args.vtt.read_text(encoding="utf-8-sig")
    words = []
    for match in WORD_PATTERN.finditer(vtt):
        word = clean_word(match.group(1))
        if not word:
            continue
        hours, minutes, seconds = int(match.group(2)), int(match.group(3)), float(match.group(4))
        words.append({
            "text": word,
            "start_seconds": round(hours * 3600 + minutes * 60 + seconds, 3),
        })
    if len(words) < 1000:
        raise RuntimeError(f"Caption parse yielded only {len(words)} timed words; refusing a partial transcript")

    visual = json.loads(args.visual_metrics.read_text())
    interval = float(visual["sampling_interval_seconds"])
    duration = float(visual["source_duration_seconds"])
    samples = []
    window_counts = []
    for sample in visual["samples"]:
        start = float(sample["timestamp_seconds"])
        end = min(duration, start + interval)
        active = [word for word in words if start <= word["start_seconds"] < end]
        window_counts.append(len(active))
        samples.append({
            "sample": sample["sample"],
            "timestamp": sample["timestamp"],
            "timestamp_seconds": sample["timestamp_seconds"],
            "frame": sample["file"],
            "word_count": len(active),
            "narration": " ".join(word["text"] for word in active),
            "timed_words": active,
        })

    args.output.mkdir(parents=True, exist_ok=True)
    transcript = " ".join(word["text"] for word in words)
    (args.output / "reference_transcript.txt").write_text(transcript + "\n", encoding="utf-8")
    (args.output / "narration_alignment.json").write_text(json.dumps({
        "video_id": visual["video_id"],
        "caption_source": "YouTube English auto-generated captions retrieved through the public Invidious API",
        "alignment_interval_seconds": interval,
        "samples": samples,
    }, indent=2, ensure_ascii=False), encoding="utf-8")

    first_word = words[0]["start_seconds"]
    last_word = words[-1]["start_seconds"]
    narration_span_minutes = (last_word - first_word) / 60
    audio = parse_ebur128(args.audio_log.read_text(errors="replace"))
    audio.update({
        "timed_word_count": len(words),
        "first_word_seconds": first_word,
        "last_word_seconds": last_word,
        "average_words_per_minute_over_caption_span": round(len(words) / narration_span_minutes, 2),
        "five_second_window_word_count": {
            "minimum": min(window_counts),
            "median": statistics.median(window_counts),
            "mean": round(statistics.mean(window_counts), 2),
            "maximum": max(window_counts),
            "silent_caption_windows": sum(count == 0 for count in window_counts),
        },
        "measurement_note": "Audio measurements describe the published narration-plus-music mix, not isolated stems.",
    })
    (args.output / "audio_metrics.json").write_text(json.dumps(audio, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(audio, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

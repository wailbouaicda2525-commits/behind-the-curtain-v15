#!/usr/bin/env python3
"""Align the reference's auto-captions to the five-second visual samples."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import statistics

INLINE_TIME_PATTERN = re.compile(r"<\d{2}:\d{2}:\d{2}\.\d{3}>")
TOKEN_PATTERN = re.compile(r"<(?P<time>\d{2}:\d{2}:\d{2}\.\d{3})>|</?c>|(?P<text>[^<]+)")


def parse_timestamp(value: str) -> float:
    hours, minutes, seconds = value.split(":")
    return round(int(hours) * 3600 + int(minutes) * 60 + float(seconds), 3)


def parse_timed_words(vtt: str) -> list[dict]:
    """Read only the newly advanced caption line from each rolling VTT cue.

    YouTube repeats the previous completed line in a second cue. Counting every
    cue duplicates narration; reading only tagged text loses each line's first
    and last words. The last non-empty line plus its inline tags preserves both.
    """
    words = []
    lines = vtt.splitlines()
    index = 0
    while index < len(lines):
        if "-->" not in lines[index]:
            index += 1
            continue
        cue_start = parse_timestamp(lines[index].split("-->", 1)[0].strip())
        index += 1
        caption_lines = []
        while index < len(lines) and "-->" not in lines[index]:
            if lines[index].strip():
                caption_lines.append(lines[index].strip())
            index += 1
        if not caption_lines or not INLINE_TIME_PATTERN.search("\n".join(caption_lines)):
            continue
        current_line = caption_lines[-1]
        pending_time = cue_start
        for token in TOKEN_PATTERN.finditer(current_line):
            if token.group("time"):
                pending_time = parse_timestamp(token.group("time"))
                continue
            for word in (token.group("text") or "").split():
                if re.fullmatch(r"\[[^\]]+\]", word):
                    continue  # [music] is a caption event, not spoken narration.
                words.append({"text": word, "start_seconds": pending_time})
    return words


def parse_ebur128(text: str) -> dict:
    summaries = text.split("Summary:")
    summary = summaries[-1].strip() if summaries else ""
    patterns = {
        "integrated_lufs": r"\bI:\s*(-?\d+(?:\.\d+)?)\s+LUFS",
        "loudness_range_lu": r"\bLRA:\s*(-?\d+(?:\.\d+)?)\s+LU",
        "true_peak_dbfs": r"\bPeak:\s*(-?\d+(?:\.\d+)?)\s+dBFS",
    }
    result = {}
    for key, pattern in patterns.items():
        match = re.search(pattern, summary)
        result[key] = float(match.group(1)) if match else None
        if key == "true_peak_dbfs" and match:
            summary = summary[:match.end()]
    return {"ebur128_summary": summary.strip(), **result}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--vtt", required=True, type=Path)
    parser.add_argument("--audio-log", required=True, type=Path)
    parser.add_argument("--visual-metrics", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    vtt = args.vtt.read_text(encoding="utf-8-sig")
    words = parse_timed_words(vtt)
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

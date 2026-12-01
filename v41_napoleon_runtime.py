"""Deterministic runtime budgets and measured narration conformance.

Planning starts with the requested runtime, not with an arbitrary chapter word
count. Long-form targets are 10–60 minutes. Each chapter receives an exact frame
allocation and a spoken-word budget; measured audio may be conformed only within
a small pitch-preserving tempo range. Larger mismatches fail before rendering.
"""
from __future__ import annotations

import math
from pathlib import Path
import subprocess
import wave

MIN_LONGFORM_SECONDS = 10 * 60
MAX_LONGFORM_SECONDS = 60 * 60
DEFAULT_FPS = 24
PLANNING_WPM = 128.0  # Measured en-GB-RyanNeural pilot delivery, not an assumption of 150+ WPM.
MIN_CHAPTER_SECONDS = 60.0
MAX_CHAPTER_SECONDS = 105.0
MAX_CHAPTERS = 48
MIN_CHAPTERS = 7
MAX_TEMPO_ADJUSTMENT = 0.06


class RuntimeBudgetError(RuntimeError):
    """The script or measured narration cannot meet the approved duration safely."""


def estimate_target_seconds(sections, target_seconds: float | None = None) -> int:
    if target_seconds is not None:
        value = float(target_seconds)
        if not MIN_LONGFORM_SECONDS <= value <= MAX_LONGFORM_SECONDS:
            raise RuntimeBudgetError("Long-form target must be between 10 and 60 minutes")
        return int(round(value))
    total_chars = sum(len(str(body)) for _, body in sections or [])
    # 8k chars -> 16:40; 20k -> 26:40; 34k -> 38:20; 60k -> 60:00.
    return max(MIN_LONGFORM_SECONDS, min(MAX_LONGFORM_SECONDS, int(round(600 + total_chars * 0.05))))


def allocate_frames(total_seconds: float, count: int, fps: int = DEFAULT_FPS) -> list[int]:
    if count <= 0:
        raise RuntimeBudgetError("At least one chapter is required")
    total_frames = int(round(float(total_seconds) * fps))
    base, remainder = divmod(total_frames, count)
    return [base + (1 if index < remainder else 0) for index in range(count)]


def build_runtime_budget(
    sections,
    forced_chapters: int = 0,
    target_seconds: float | None = None,
    fps: int = DEFAULT_FPS,
    planning_wpm: float = PLANNING_WPM,
) -> dict:
    target = estimate_target_seconds(sections, target_seconds)
    feasible_min = max(MIN_CHAPTERS, math.ceil(target / MAX_CHAPTER_SECONDS))
    feasible_max = min(MAX_CHAPTERS, math.floor(target / MIN_CHAPTER_SECONDS))
    if feasible_min > feasible_max:
        raise RuntimeBudgetError("No chapter count can satisfy the requested runtime and chapter-length policy")
    if forced_chapters:
        count = int(forced_chapters)
        if not feasible_min <= count <= feasible_max:
            raise RuntimeBudgetError(
                f"Forced chapter count {count} is incompatible with {target / 60:.2f} minutes; "
                f"use {feasible_min}–{feasible_max} chapters"
            )
    else:
        count = max(feasible_min, min(feasible_max, int(round(target / 82.5))))
    frames = allocate_frames(target, count, fps)
    chapters = []
    for index, frame_count in enumerate(frames):
        seconds = frame_count / fps
        target_words = seconds * planning_wpm / 60.0
        chapters.append({
            "index": index,
            "target_frames": frame_count,
            "target_seconds": round(seconds, 6),
            "word_minimum": int(math.floor(target_words * 0.94)),
            "word_target": int(round(target_words)),
            "word_maximum": int(math.ceil(target_words * 1.06)),
        })
    return {
        "target_seconds": target,
        "target_frames": int(round(target * fps)),
        "fps": fps,
        "planning_wpm": planning_wpm,
        "chapter_count": count,
        "feasible_chapter_range": [feasible_min, feasible_max],
        "chapter_policy_seconds": [MIN_CHAPTER_SECONDS, MAX_CHAPTER_SECONDS],
        "maximum_tempo_adjustment": MAX_TEMPO_ADJUSTMENT,
        "chapters": chapters,
    }


def validate_script_word_budget(script: dict, budget: dict) -> None:
    chapters = script.get("chapters") or []
    expected = budget["chapters"]
    if len(chapters) != len(expected):
        raise RuntimeBudgetError(f"Script has {len(chapters)} chapters; runtime budget requires {len(expected)}")
    errors = []
    for index, (chapter, allocation) in enumerate(zip(chapters, expected), 1):
        words = len(str(chapter.get("narration") or "").split())
        chapter["runtime_word_count"] = words
        chapter["target_seconds"] = allocation["target_seconds"]
        chapter["target_frames"] = allocation["target_frames"]
        if not allocation["word_minimum"] <= words <= allocation["word_maximum"]:
            errors.append(
                f"chapter {index}: {words} words, allowed {allocation['word_minimum']}–{allocation['word_maximum']}"
            )
    if errors:
        raise RuntimeBudgetError("Script must be revised before narration: " + "; ".join(errors))


def atempo_chain(tempo: float) -> str:
    """FFmpeg atempo accepts 0.5–2.0 per stage; chain larger safe ratios."""
    if not 0.25 <= tempo <= 4.0:
        raise RuntimeBudgetError(f"Unsupported narration tempo ratio {tempo}")
    stages = []
    remaining = float(tempo)
    while remaining > 2.0:
        stages.append(2.0)
        remaining /= 2.0
    while remaining < 0.5:
        stages.append(0.5)
        remaining /= 0.5
    stages.append(remaining)
    return ",".join(f"atempo={value:.9f}" for value in stages)


def wav_duration(path: str | Path) -> float:
    with wave.open(str(path), "rb") as handle:
        return handle.getnframes() / float(handle.getframerate())


def conform_audio_to_wav(ffmpeg: str, source: str | Path, output: str | Path, tempo: float) -> float:
    """Pitch-preserving measured conformance; returns the actual output duration."""
    subprocess.run([
        ffmpeg, "-y", "-v", "error", "-i", str(source), "-af", atempo_chain(tempo),
        "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", str(output),
    ], check=True)
    return wav_duration(output)


def require_safe_tempo(tempo: float, context: str = "narration") -> None:
    if not 1.0 - MAX_TEMPO_ADJUSTMENT <= tempo <= 1.0 + MAX_TEMPO_ADJUSTMENT:
        raise RuntimeBudgetError(
            f"{context} needs tempo {tempo:.4f}; allowed {1.0 - MAX_TEMPO_ADJUSTMENT:.2f}–"
            f"{1.0 + MAX_TEMPO_ADJUSTMENT:.2f}. Revise the script instead of over-speeding narration."
        )

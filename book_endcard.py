#!/usr/bin/env python3
"""The owner's book, shown ONCE at the very end of every story (owner, 2026-12-01: "add my book, only shown
at the end so they buy it" — https://www.amazon.com/dp/B0HT8718HT).

``append_book_endcard`` glues a 4-second end card after the last frame of the master: the real cover of
THE DECLASSIFIED VAULT on the stream's paper, one hairline frame, the title in Cinzel, "AVAILABLE ON
AMAZON" and the address of the book.  Nothing else changes — the story itself (frame 0 cover trick,
footage, narration) is untouched, so TikTok, Facebook Reels and YouTube Shorts all receive the same
master + the end card, and the first ``seconds`` of audio stay the narration (the tail is silence).

``verify_endcard`` proves it: same canvas and frame rate, exactly ``seconds`` more frames, the first
card frame equals the rendered card, the frame before it is still the live story, audio runs to the end.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from tiktok_oneframe_cover import (
    CANVAS_H, CANVAS_W, CRIMSON, FPS, GRID_SAFE_BOTTOM, GRID_SAFE_TOP, HAIRLINE, INK, PAPER, _load_font, _paper, ffmpeg_exe,
)

ROOT = Path(__file__).resolve().parent
BOOK_ASIN = "B0HT8718HT"
BOOK_URL = f"https://www.amazon.com/dp/{BOOK_ASIN}"
BOOK_URL_SHORT = f"amazon.com/dp/{BOOK_ASIN}"
BOOK_TITLE = "THE DECLASSIFIED VAULT"
BOOK_SUBTITLE = ("25 SECRET COLD WAR, CIA & KGB FILES", "86 FULL-COLOR PAGES  •  PAPERBACK & KINDLE")
BOOK_COVER = ROOT / "assets" / "book1_cover.png"
ENDCARD_SECONDS = 4.0
ENDCARD_NAME = "book_endcard.png"


def book_footer() -> str:
    """The buy line appended at the END of the Facebook / YouTube descriptions (clickable there)."""
    return f"\n\n📚 THE DECLASSIFIED VAULT — the official illustrated book: {BOOK_URL}"


def _tracked(draw: ImageDraw.ImageDraw, cx: int, y: int, text: str, font: ImageFont.FreeTypeFont,
             fill: tuple[int, int, int], tracking: int) -> None:
    widths = [draw.textlength(ch, font=font) for ch in text]
    total = sum(widths) + tracking * (len(text) - 1)
    x = cx - total / 2
    for ch, w in zip(text, widths):
        draw.text((x, y), ch, font=font, fill=fill, anchor="lm")
        x += w + tracking


def render_endcard(out_path: Path | str, cover_path: Path | str = BOOK_COVER) -> dict[str, Any]:
    """1080x1920 end card in the stream's identity: paper, hairline frame, the real book cover, Cinzel title."""
    out_path = Path(out_path)
    canvas = _paper(CANVAS_W, CANVAS_H, seed=11)
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((64, 64, CANVAS_W - 64, CANVAS_H - 64), outline=HAIRLINE, width=2)

    # the real cover, straight, with an offset crimson plate and a soft shadow (same vocabulary as the miniature)
    with Image.open(cover_path) as src:
        cover = src.convert("RGB")
    cover_w = 600
    cover_h = int(round(cover.height * cover_w / cover.width))
    cover = cover.resize((cover_w, cover_h), Image.LANCZOS)
    top = GRID_SAFE_TOP + 120
    left = (CANVAS_W - cover_w) // 2
    box = (left, top, left + cover_w, top + cover_h)
    shadow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rectangle((box[0] + 14, box[1] + 18, box[2] + 14, box[3] + 18), fill=(40, 20, 16, 90))
    canvas = Image.alpha_composite(canvas.convert("RGBA"), shadow.filter(ImageFilter.GaussianBlur(14))).convert("RGB")
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((box[0] - 18, box[1] - 18, box[2] + 18, box[3] + 18), outline=CRIMSON, width=2)
    canvas.paste(cover, (box[0], box[1]))

    label_font = ImageFont.truetype(str(ROOT / "fonts" / "Montserrat-Bold.ttf"), 26)
    _tracked(draw, CANVAS_W // 2, GRID_SAFE_TOP + 48, "THE BOOK", label_font, CRIMSON, 10)

    y = box[3] + 64
    title = BOOK_TITLE
    title_font = _load_font(44)
    for size in range(84, 43, -2):                      # largest Cinzel size that fits the name width
        candidate = _load_font(size)
        if draw.textlength(title, font=candidate) <= CANVAS_W - 2 * 120:
            title_font = candidate
            break
    draw.text((CANVAS_W // 2, y), title, font=title_font, fill=INK, anchor="mm")
    y += int(title_font.size * 0.95)
    draw.rectangle((CANVAS_W // 2 - 120, y, CANVAS_W // 2 + 120, y + 4), fill=CRIMSON)
    y += 56
    sub_font = ImageFont.truetype(str(ROOT / "fonts" / "Montserrat-Bold.ttf"), 24)
    for line in BOOK_SUBTITLE:
        _tracked(draw, CANVAS_W // 2, y, line, sub_font, (70, 58, 52), 3)
        y += 44

    button_top = min(y + 36, GRID_SAFE_BOTTOM - 220)
    draw.rectangle((140, button_top, CANVAS_W - 140, button_top + 92), fill=CRIMSON)
    button_font = ImageFont.truetype(str(ROOT / "fonts" / "Montserrat-ExtraBold.ttf"), 36)
    _tracked(draw, CANVAS_W // 2, button_top + 46, "AVAILABLE ON AMAZON", button_font, (255, 252, 248), 4)
    url_font = ImageFont.truetype(str(ROOT / "fonts" / "Montserrat-Bold.ttf"), 34)
    draw.text((CANVAS_W // 2, button_top + 92 + 56), BOOK_URL_SHORT, font=url_font, fill=INK, anchor="mm")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, "PNG")
    return {"endcard_path": str(out_path), "canvas": [CANVAS_W, CANVAS_H], "asin": BOOK_ASIN, "url": BOOK_URL,
            "cover": str(cover_path), "book": BOOK_TITLE, "seconds": ENDCARD_SECONDS,
            "book_box": list(box), "url_bottom": button_top + 92 + 56 + 20}


def _run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def append_endcard(video_in: Path | str, endcard_png: Path | str, video_out: Path | str, seconds: float = ENDCARD_SECONDS,
                   crf: int = 17) -> Path:
    """Master + ``seconds`` of the end card.  Same canvas, frame rate and audio characteristics; the audio
    stream is padded with silence so it still runs to the last frame."""
    video_in, video_out = Path(video_in), Path(video_out)
    video_out.parent.mkdir(parents=True, exist_ok=True)
    total = media_duration(video_in) + float(seconds)
    _run([
        ffmpeg_exe(), "-y", "-v", "error",
        "-i", str(video_in), "-loop", "1", "-t", f"{seconds}", "-i", str(endcard_png),
        "-filter_complex",
        f"[1:v]scale={CANVAS_W}:{CANVAS_H},fps={FPS},format=yuv420p,setsar=1[card];"
        f"[0:v][card]concat=n=2:v=1:a=0,format=yuv420p[v];"
        f"[0:a]apad=whole_dur={total:.3f}[a]",
        "-map", "[v]", "-map", "[a]",
        "-c:v", "libx264", "-profile:v", "high", "-level:v", "4.1", "-preset", "medium", "-crf", str(crf),
        "-pix_fmt", "yuv420p", "-fps_mode", "passthrough",
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart", "-map_metadata", "-1",
        str(video_out),
    ])
    return video_out


def media_duration(path: Path | str) -> float:
    """Duration in seconds: ffprobe when installed, else OpenCV (same fallback as probe_video)."""
    import shutil

    ffprobe = shutil.which("ffprobe")
    if ffprobe:
        out = subprocess.check_output([ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)], text=True)
        return float(out.strip().splitlines()[0])
    import cv2

    capture = cv2.VideoCapture(str(path))
    try:
        fps = float(capture.get(cv2.CAP_PROP_FPS)) or FPS
        return int(capture.get(cv2.CAP_PROP_FRAME_COUNT)) / fps
    finally:
        capture.release()


def _pcm_48k(path: Path | str) -> np.ndarray:
    """Decoded 16-bit mono PCM at 48 kHz (fixed rate so seconds can be counted)."""
    raw = subprocess.check_output([ffmpeg_exe(), "-v", "error", "-i", str(path), "-vn", "-sn", "-dn", "-map", "0:a:0",
                                   "-ac", "1", "-ar", "48000", "-acodec", "pcm_s16le", "-f", "s16le", "-"],
                                  stderr=subprocess.DEVNULL)
    return np.frombuffer(raw, dtype=np.int16)


def _frame_at(path: Path | str, index: int) -> np.ndarray:
    import cv2

    capture = cv2.VideoCapture(str(path))
    capture.set(cv2.CAP_PROP_POS_FRAMES, int(index))
    ok, frame = capture.read()
    capture.release()
    if not ok:
        raise RuntimeError(f"cannot read frame {index} of {path}")
    return cv2.cvtColor(frame, cv2.COLOR_BGR2RGB).astype(np.int16)


def _mad(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.mean(np.abs(a.astype(np.int16) - b.astype(np.int16))))


def verify_endcard(video_in: Path | str, video_out: Path | str, endcard_png: Path | str,
                   seconds: float = ENDCARD_SECONDS) -> dict[str, Any]:
    """Prove the end card: story untouched (same canvas / fps, same first frames), card only at the end."""
    from tiktok_oneframe_cover import probe_video

    before, after = probe_video(video_in), probe_video(video_out)
    failures: list[str] = []
    if (before["width"], before["height"]) != (after["width"], after["height"]):
        failures.append(f"canvas changed: {before['width']}x{before['height']} -> {after['width']}x{after['height']}")
    if abs(before["fps"] - after["fps"]) > 0.01:
        failures.append(f"fps changed: {before['fps']} -> {after['fps']}")
    expected_extra = int(round(seconds * before["fps"]))
    if after["frames"] != before["frames"] + expected_extra:
        failures.append(f"frames: {before['frames']} -> {after['frames']} (expected +{expected_extra})")
    if abs((after["duration"] - before["duration"]) - seconds) > 0.25:
        failures.append(f"duration: {before['duration']:.3f} -> {after['duration']:.3f} (expected +{seconds:g}s)")
    if not after.get("audio"):
        failures.append("no audio stream")
    with Image.open(endcard_png) as card:
        card_rgb = np.asarray(card.convert("RGB"), dtype=np.int16)
    card_mad = last_story_mad = first_mad = float("nan")
    try:
        card_mad = _mad(_frame_at(video_out, before["frames"]), card_rgb)
        if card_mad > 14:
            failures.append(f"first end-card frame differs from the rendered card (MAD {card_mad:.1f})")
        last_story_mad = _mad(_frame_at(video_out, before["frames"] - 1), card_rgb)
        if last_story_mad <= 14:
            failures.append("the frame before the end card is already the card")
        first_mad = _mad(_frame_at(video_in, 0), _frame_at(video_out, 0))
        if first_mad > 14:
            failures.append(f"frame 0 changed (MAD {first_mad:.1f})")
    except RuntimeError as exc:                             # e.g. the card frames simply do not exist
        failures.append(f"end-card frames unreadable: {exc}")
    audio = _pcm_48k(video_out)
    audio_seconds = len(audio) / 48000.0
    if abs(audio_seconds - after["duration"]) > 0.35:
        failures.append(f"audio runs {audio_seconds:.2f}s but the video runs {after['duration']:.2f}s")
    tail = audio[int((before["duration"] + 0.4) * 48000):]
    tail_rms = float(np.sqrt(np.mean((tail.astype(np.float64) / 32768.0) ** 2))) if len(tail) else 0.0
    if tail_rms > 0.02:
        failures.append(f"the end-card tail is not silent (RMS {tail_rms:.3f})")
    return {"verified": not failures, "failures": failures, "seconds": seconds, "card_frames": expected_extra,
            "card_mad": None if card_mad != card_mad else round(card_mad, 2), "before": before, "after": after,
            "tail_rms": round(tail_rms, 4)}


def append_book_endcard(video: Path | str, work_dir: Path | str, media_qa: dict[str, Any] | None = None,
                        seconds: float = ENDCARD_SECONDS) -> tuple[Path, dict[str, Any], dict[str, Any]]:
    """Render the card, append it to the master, verify it and return (new master, updated media QA, report)."""
    from tiktok_oneframe_cover import probe_video

    video = Path(video)
    work_dir = Path(work_dir)
    card = render_endcard(work_dir / ENDCARD_NAME)
    out = append_endcard(video, card["endcard_path"], work_dir / f"{video.stem}-book.mp4", seconds=seconds)
    verification = verify_endcard(video, out, card["endcard_path"], seconds=seconds)
    if not verification["verified"]:
        raise RuntimeError("book end card QA failed: " + "; ".join(verification["failures"]))
    probe = probe_video(out)
    qa = dict(media_qa or {})
    qa.update({"duration_seconds": round(float(probe["duration"]), 3), "frames": int(probe["frames"]), "fps": float(probe["fps"]),
               "width": int(probe["width"]), "height": int(probe["height"])})
    report = {**card, "video": str(out), "verification": verification}
    return out, qa, report


__all__ = ["BOOK_ASIN", "BOOK_URL", "BOOK_URL_SHORT", "BOOK_TITLE", "ENDCARD_SECONDS", "ENDCARD_NAME", "book_footer",
           "render_endcard", "append_endcard", "verify_endcard", "append_book_endcard"]

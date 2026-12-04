#!/usr/bin/env python3
"""Professional YouTube-only book promotion at the end of each Short.

The YouTube copy receives a branded image card, a short narrator line, and an Amazon URL.
TikTok and Facebook always receive the untouched story with no book promotion.
"""
from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from tiktok_oneframe_cover import (
    CANVAS_H, CANVAS_W, CRIMSON, FPS, GRID_SAFE_BOTTOM, GRID_SAFE_TOP, HAIRLINE, INK, _load_font, _paper, ffmpeg_exe,
)

ROOT = Path(__file__).resolve().parent
BOOK_ASIN = "B0HT8718HT"
BOOK_URL = f"https://www.amazon.com/dp/{BOOK_ASIN}"
BOOK_URL_SHORT = f"amazon.com/dp/{BOOK_ASIN}"
BOOK_TITLE = "THE DECLASSIFIED VAULT"
BOOK_SUBTITLE = ("25 SECRET COLD WAR, CIA & KGB FILES", "86 FULL-COLOR PAGES  •  PAPERBACK & KINDLE")
BOOK_COVER = ROOT / "assets" / "book1_cover.png"
MIN_ENDCARD_SECONDS = 4.0
ENDCARD_NAME = "book_endcard.png"
# The narrator's own voice (same edge-tts voice / rate / pitch as the story) says the book exists.
NARRATOR_VOICE = ("en-GB-RyanNeural", "+8%", "-2Hz")
VOICE_LINE_LINKED = ("This story is one of twenty-five secret files in our book, The Declassified Vault. "
                     "Available now on Amazon. The link is in the description.")
ZOOM = 0.06                                            # slow push-in on the cover, so the card reads as a clip


def book_footer() -> str:
    """The buy line appended at the END of the YouTube description only (clickable there)."""
    return f"\n\n📚 THE DECLASSIFIED VAULT — the official illustrated book: {BOOK_URL}"


def _tracked(draw: ImageDraw.ImageDraw, cx: int, y: int, text: str, font: ImageFont.FreeTypeFont,
             fill: tuple[int, int, int], tracking: int) -> None:
    widths = [draw.textlength(ch, font=font) for ch in text]
    total = sum(widths) + tracking * (len(text) - 1)
    x = cx - total / 2
    for ch, w in zip(text, widths):
        draw.text((x, y), ch, font=font, fill=fill, anchor="lm")
        x += w + tracking


def render_endcard(out_path: Path | str, with_url: bool = True, cover_path: Path | str = BOOK_COVER) -> dict[str, Any]:
    """1080x1920 book end card in the stream's identity."""
    out_path = Path(out_path)
    canvas = _paper(CANVAS_W, CANVAS_H, seed=11)
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((64, 64, CANVAS_W - 64, CANVAS_H - 64), outline=HAIRLINE, width=2)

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
    title_font = _load_font(44)
    for size in range(84, 43, -2):                      # largest Cinzel size that fits the name width
        candidate = _load_font(size)
        if draw.textlength(BOOK_TITLE, font=candidate) <= CANVAS_W - 2 * 120:
            title_font = candidate
            break
    draw.text((CANVAS_W // 2, y), BOOK_TITLE, font=title_font, fill=INK, anchor="mm")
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
    button_text = "AVAILABLE ON AMAZON" if with_url else "AVAILABLE NOW"
    _tracked(draw, CANVAS_W // 2, button_top + 46, button_text, button_font, (255, 252, 248), 4)
    url_bottom = None
    if with_url:
        url_font = ImageFont.truetype(str(ROOT / "fonts" / "Montserrat-Bold.ttf"), 34)
        draw.text((CANVAS_W // 2, button_top + 92 + 56), BOOK_URL_SHORT, font=url_font, fill=INK, anchor="mm")
        url_bottom = button_top + 92 + 56 + 20

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, "PNG")
    return {"endcard_path": str(out_path), "with_url": bool(with_url), "canvas": [CANVAS_W, CANVAS_H], "asin": BOOK_ASIN,
            "url": BOOK_URL if with_url else None, "cover": str(cover_path), "book": BOOK_TITLE, "button": button_text,
            "book_box": list(box), "url_bottom": url_bottom}


# --- narrator voice -----------------------------------------------------------------------------------------------
def synthesize_voice(text: str, mp3_path: Path | str, voice: str = NARRATOR_VOICE[0], rate: str = NARRATOR_VOICE[1],
                     pitch: str = NARRATOR_VOICE[2]) -> Path:
    """edge-tts in the narrator's voice (raises when the service is unreachable)."""
    import edge_tts

    mp3_path = Path(mp3_path)
    mp3_path.parent.mkdir(parents=True, exist_ok=True)

    async def _run() -> None:
        audio = bytearray()
        async for item in edge_tts.Communicate(text, voice, rate=rate, pitch=pitch).stream():
            if item["type"] == "audio":
                audio.extend(item["data"])
        if not audio:
            raise RuntimeError("edge-tts returned no audio for the book line")
        mp3_path.write_bytes(audio)

    asyncio.run(_run())
    return mp3_path


def _ffprobe_audio(path: Path | str) -> dict[str, Any]:
    """Audio layout of a file: ffprobe when installed, else the stream's production default (48 kHz stereo)."""
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return {"sample_rate": 48000, "channels": 2, "layout": "stereo"}
    out = subprocess.check_output([ffprobe, "-v", "error", "-select_streams", "a:0", "-show_entries",
                                   "stream=sample_rate,channels,channel_layout", "-of", "json", str(path)], text=True)
    probe = json.loads(out)
    streams = probe.get("streams") or []
    stream = streams[0] if streams else {}
    sample_rate = int(stream.get("sample_rate") or 48000)
    channels = int(stream.get("channels") or 2)
    layout = str(stream.get("channel_layout") or ("stereo" if channels == 2 else "mono"))
    return {"sample_rate": sample_rate, "channels": channels, "layout": layout}


def audio_duration(path: Path | str) -> float:
    """Seconds of audio, measured by decoding with ffmpeg (works for mp3 and wav alike, with or without ffprobe)."""
    return len(_pcm_48k(path)) / 48000.0


def media_duration(path: Path | str) -> float:
    """Duration in seconds: ffprobe when installed, else OpenCV (same fallback as probe_video)."""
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


def _run(cmd: list[str]) -> None:
    """Run ffmpeg/ffprobe and surface its own diagnosis instead of a bare exit code.

    Without this the receipt only ever recorded the 500-char argv echo of a
    CalledProcessError, which is why the 2026-12-03 YouTube Shorts failure
    ("skipped_book_endcard_failed") could not be diagnosed from production.
    """
    result = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if result.returncode != 0:
        raise RuntimeError(
            f"{Path(cmd[0]).name} exited {result.returncode}: "
            f"{(result.stderr or '').strip()[-1500:] or 'no stderr'}"
        )


def voice_wav(mp3_path: Path | str, wav_path: Path | str, sample_rate: int = 48000, channels: int = 2) -> Path:
    wav_path = Path(wav_path)
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    _run([ffmpeg_exe(), "-y", "-v", "error", "-i", str(mp3_path), "-vn", "-ac", str(channels), "-ar", str(sample_rate),
          "-c:a", "pcm_s16le", str(wav_path)])
    return wav_path


# --- the clip -------------------------------------------------------------------------------------------------------
def append_endcard(video_in: Path | str, endcard_png: Path | str, video_out: Path | str, seconds: float,
                   voice: Path | str | None = None, crf: int = 17) -> Path:
    """Master + ``seconds`` of the card (slow push-in) + the narrator's line.  Same canvas, frame rate and audio
    layout; the story audio is padded with silence so it still runs to the last frame."""
    video_in, video_out = Path(video_in), Path(video_out)
    video_out.parent.mkdir(parents=True, exist_ok=True)
    story = media_duration(video_in)
    total = story + float(seconds)
    audio_in = _ffprobe_audio(video_in)
    fmt = f"aformat=sample_rates={audio_in['sample_rate']}:channel_layouts={audio_in['layout']}"
    graph = (
        # Normalize *both* inputs: real masters can carry a subtly non-square SAR
        # (for example 10240:10239), while the rendered card is square-pixel 1:1.
        # concat requires exact agreement even when the visible canvas is identical.
        f"[0:v]setsar=1[storyv];"
        f"[1:v]scale=w='{CANVAS_W}*(1+{ZOOM}*t/{seconds})':h='{CANVAS_H}*(1+{ZOOM}*t/{seconds})':eval=frame,"
        f"crop={CANVAS_W}:{CANVAS_H},fps={FPS},format=yuv420p,setsar=1[card];"
        f"[storyv][card]concat=n=2:v=1:a=0,format=yuv420p[v];"
        f"[0:a]apad=whole_dur={total:.3f},{fmt}[story]"
    )
    inputs = ["-i", str(video_in), "-loop", "1", "-framerate", str(FPS), "-t", f"{seconds}", "-i", str(endcard_png)]
    if voice:
        start_ms = int(round((story + 0.35) * 1000))
        graph += (
            f";[2:a]adelay={start_ms}:all=1,apad=whole_dur={total:.3f},{fmt}[voice]"
            f";[story][voice]amix=inputs=2:duration=first:normalize=0[a]"
        )
        inputs += ["-i", str(voice)]
    else:
        graph += ";[story]anull[a]"
    encode = [
        "-c:v", "libx264", "-profile:v", "high", "-level:v", "4.1", "-preset", "medium", "-crf", str(crf),
        "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart", "-map_metadata", "-1",
    ]
    base = [ffmpeg_exe(), "-y", "-v", "error", *inputs,
            "-filter_complex", graph, "-map", "[v]", "-map", "[a]", *encode]
    # `-fps_mode` exists only in ffmpeg >= 5.1 (and `-vsync` was removed again in 8),
    # so the flag cannot be hard-coded across runners. The story is already CFR at FPS,
    # so omitting it yields the same frames: prefer passthrough where it works and fall
    # back to the plain encode rather than losing the whole YouTube upload.
    try:
        _run([*base, "-fps_mode", "passthrough", str(video_out)])
    except RuntimeError as exc:
        if "fps_mode" not in str(exc):
            raise
        print(f"::warning title=FFMPEG WITHOUT FPS_MODE::{str(exc)[:200]} — retrying without frame-rate passthrough.",
              flush=True)
        _run([*base, str(video_out)])
    return video_out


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


def _pcm_48k(path: Path | str) -> np.ndarray:
    """Decoded 16-bit mono PCM at 48 kHz (fixed rate so seconds can be counted)."""
    raw = subprocess.check_output([ffmpeg_exe(), "-v", "error", "-i", str(path), "-vn", "-sn", "-dn", "-map", "0:a:0",
                                   "-ac", "1", "-ar", "48000", "-acodec", "pcm_s16le", "-f", "s16le", "-"],
                                  stderr=subprocess.DEVNULL)
    return np.frombuffer(raw, dtype=np.int16)


def verify_endcard(video_in: Path | str, video_out: Path | str, endcard_png: Path | str, seconds: float,
                   voice: bool = True) -> dict[str, Any]:
    """Prove the ending: story untouched (same canvas / fps / frame 0), card only at the end, voice in the tail."""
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
    card_mad = float("nan")
    try:
        card_mad = _mad(_frame_at(video_out, before["frames"]), card_rgb)
        if card_mad > 14:
            failures.append(f"first end-card frame differs from the rendered card (MAD {card_mad:.1f})")
        if _mad(_frame_at(video_out, before["frames"] - 1), card_rgb) <= 14:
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
    if voice and tail_rms < 0.005:
        failures.append(f"the narrator's book line is missing in the tail (RMS {tail_rms:.4f})")
    if not voice and tail_rms > 0.02:
        failures.append(f"the end-card tail is not silent (RMS {tail_rms:.3f})")
    return {"verified": not failures, "failures": failures, "seconds": seconds, "card_frames": expected_extra,
            "card_mad": None if card_mad != card_mad else round(card_mad, 2), "voice": bool(voice), "before": before,
            "after": after, "tail_rms": round(tail_rms, 4)}


def _book_clip(video: Path, work_dir: Path, tag: str, with_url: bool, line: str) -> dict[str, Any]:
    """Render the card, speak the line (best effort), append, verify.  Raises when the clip itself cannot be built."""
    card = render_endcard(work_dir / ENDCARD_NAME, with_url=with_url)
    voice_path, voice_seconds, voice_error = None, 0.0, None
    try:
        mp3 = synthesize_voice(line, work_dir / f"book_line_{tag}.mp3")
        voice_seconds = audio_duration(mp3)
        if voice_seconds <= 0.2:
            raise RuntimeError("edge-tts produced an empty book line")
        layout = _ffprobe_audio(video)
        voice_path = voice_wav(mp3, work_dir / f"book_line_{tag}.wav", layout["sample_rate"], layout["channels"])
    except Exception as exc:                                # the clip still ships, silently, and says so
        voice_error = str(exc)[:300]
        print(f"::warning title=BOOK LINE NOT SPOKEN::{voice_error}", flush=True)
    seconds = max(MIN_ENDCARD_SECONDS, round(voice_seconds + 0.9, 2)) if voice_path else MIN_ENDCARD_SECONDS
    out = append_endcard(video, card["endcard_path"], work_dir / f"{video.stem}-book-{tag}.mp4", seconds, voice=voice_path)
    verification = verify_endcard(video, out, card["endcard_path"], seconds, voice=voice_path is not None)
    if not verification["verified"]:
        raise RuntimeError(f"book end card QA failed ({tag}): " + "; ".join(verification["failures"]))
    return {**card, "video": str(out), "seconds": seconds, "voice": voice_path is not None, "voice_seconds": round(voice_seconds, 2),
            "voice_line": line, "voice_error": voice_error, "verification": verification}


def prepare_book_endcards(video: Path | str, work_dir: Path | str, media_qa: dict[str, Any] | None = None) -> dict[str, Any]:
    """Build the promotional ending for YouTube only; TikTok and Facebook remain untouched."""
    from tiktok_oneframe_cover import probe_video

    video, work_dir = Path(video), Path(work_dir)
    youtube = _book_clip(video, work_dir, "youtube", with_url=True, line=VOICE_LINE_LINKED)
    probe = probe_video(youtube["video"])
    qa = dict(media_qa or {})
    qa.update({"duration_seconds": round(float(probe["duration"]), 3), "frames": int(probe["frames"]), "fps": float(probe["fps"]),
               "width": int(probe["width"]), "height": int(probe["height"])})
    return {"status": "appended", "tiktok": {"status": "not_shown"},
            "facebook": {"status": "not_shown"}, "youtube": youtube, "youtube_media_qa": qa,
            "seconds": {"youtube": youtube["seconds"]}}


def endcard_summary(prepared: dict[str, Any] | None) -> dict[str, Any]:
    """Compact record for the history row / receipt (no verification blobs)."""
    if not prepared:
        return {"status": "disabled"}
    summary = {"status": prepared.get("status"), "asin": BOOK_ASIN, "book": BOOK_TITLE,
               "tiktok": {"status": "not_shown"}, "facebook": {"status": "not_shown"}}
    clip = prepared.get("youtube") or {}
    summary["youtube"] = {"seconds": clip.get("seconds"), "voice": clip.get("voice"),
                          "with_url": clip.get("with_url"), "voice_error": clip.get("voice_error")}
    return summary


__all__ = ["BOOK_ASIN", "BOOK_URL", "BOOK_URL_SHORT", "BOOK_TITLE", "MIN_ENDCARD_SECONDS", "ENDCARD_NAME",
           "VOICE_LINE_LINKED", "book_footer", "render_endcard",
           "synthesize_voice", "voice_wav", "append_endcard", "verify_endcard", "prepare_book_endcards", "endcard_summary"]

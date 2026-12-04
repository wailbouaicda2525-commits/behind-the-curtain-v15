#!/usr/bin/env python3
"""TikTok ONE-FRAME clean cover ("Sunny Day" style) for BEHIND THE CURTAIN stories.

Owner trick (2026-12-01): TikTok cannot receive a separate cover image through
Buffer, it can only pick a frame of the video (``metadata.thumbnailOffset`` in
milliseconds).  So the clean cover is baked into exactly ONE frame of the
TikTok asset — frame 0 at 0.00 s (1/30 s = 0.033 s) — and the post is sent with
``thumbnailOffset = 0``.  The profile grid therefore shows the designed cover
while the viewer never notices it: the live story and its sound start at 0 s
and the first live frame is already on screen at 0.033 s.

The clean cover follows the "Sunny Day" recipe only:

  * the real image   — a sourced archival photo (or a real frame of the story)
  * the thin frame   — one hairline poster frame (+ an offset hairline plate)
  * the big name     — the story name in large serif caps, nothing else

No AI visuals, no hook text, no subtitle, no CTA.  Frame 0 is REPLACED (not
prepended): frame count, duration and the audio stream stay identical to the
master story, so there is no A/V drift at all.

Usage (standalone):
  python3 tiktok_oneframe_cover.py --video story.mp4 --name "EAST BERLIN" \
      --photo archive.jpg --out story-tiktok-oneframe.mp4

  python3 tiktok_oneframe_cover.py --plan /tmp/napoleon_vvs_eu-2030/plan.json

The NAPOLEON VVS publisher calls :func:`prepare_tiktok_oneframe_asset` directly.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, asdict
from itertools import combinations
from pathlib import Path
from typing import Any, Iterable, Sequence

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

try:  # OpenCV is a runtime requirement of the story pipeline; frame QA needs it.
    import cv2  # type: ignore
except Exception:  # pragma: no cover - only on machines without cv2
    cv2 = None  # type: ignore

UTC = dt.timezone.utc
ROOT = Path(__file__).resolve().parent

# --- One-frame policy -----------------------------------------------------------------------
CANVAS_W, CANVAS_H = 1080, 1920          # 9:16 TikTok canvas
FPS = 30
ONEFRAME_SECONDS = 1.0 / FPS             # 0.0333 s = 1/30 s
ONEFRAME_FRAMES = 1
ONEFRAME_FRAME_INDEX = 0                 # 0.00 s
ONEFRAME_THUMBNAIL_OFFSET_MS = 0         # Buffer metadata.thumbnailOffset (ms) -> frame 0
# TikTok's 3:4 profile-grid crop of a 9:16 video: the central 1080x1440 band.
GRID_SAFE_TOP, GRID_SAFE_BOTTOM = 240, 1680

# --- "Sunny Day" look -----------------------------------------------------------------------
PAPER = (244, 241, 236)
INK = (26, 20, 18)
CRIMSON = (128, 22, 30)
CRIMSON_DEEP = (70, 10, 18)
HAIRLINE = (72, 58, 52)
TITLE_FONT_PATH = ROOT / "fonts" / "Cinzel-Var.ttf"       # SIL OFL 1.1 (bundled, see fonts/OFL-Cinzel.txt)
MICRO_FONT_PATH = ROOT / "fonts" / "Montserrat-Bold.ttf"
TITLE_WEIGHT = 700
TITLE_SIZES = (204, 188, 172, 156, 140, 124, 110, 96, 84)
TITLE_MAX_LINES = 3
NAME_MARGIN_X = 120                                       # name/photo width = 840 px
NAME_TOP = GRID_SAFE_TOP + 96                             # 336
PHOTO_BOTTOM = GRID_SAFE_BOTTOM - 64                      # 1616
PHOTO_MIN_TOP = 800
PHOTO_GAP = 56
FRAME_INSET = 64
OFFSET_PLATE_SHIFT = 22
HAIRLINE_WIDTH = 2
EXCLUDED_PHOTO_SOURCES = re.compile(
    r"\.svg|Flag_of|/maps?/|Locator|locator|Map_of|_map\.|occupation", re.I)


# --- Layout ---------------------------------------------------------------------------------
@dataclass(frozen=True)
class CoverLayout:
    canvas: tuple[int, int]
    frame: tuple[int, int, int, int]          # outer hairline poster frame
    name_lines: tuple[str, ...]
    name_size: int
    name_step: int                            # cap-to-cap distance between lines
    name_cap_top: int                         # cap top below the ascender line (anchor "mt")
    name_box: tuple[int, int, int, int]
    rule: tuple[int, int, int, int]           # short crimson hairline under the name
    photo: tuple[int, int, int, int]
    plate: tuple[int, int, int, int]          # offset hairline plate around the photo
    signature: tuple[int, int, int, int] | None

    @property
    def key_elements(self) -> list[tuple[int, int, int, int]]:
        boxes = [self.name_box, self.photo]
        if self.signature:
            boxes.append(self.signature)
        return boxes

    def inside_grid_safe_zone(self) -> bool:
        return all(
            top >= GRID_SAFE_TOP and bottom <= GRID_SAFE_BOTTOM and left >= 0 and right <= CANVAS_W
            for left, top, right, bottom in self.key_elements
        )


def _load_font(size: int, weight: int = TITLE_WEIGHT) -> ImageFont.FreeTypeFont:
    font = ImageFont.truetype(str(TITLE_FONT_PATH), size)
    try:
        font.set_variation_by_axes([weight])
    except Exception:
        pass
    return font


def _measure(text: str, font: ImageFont.FreeTypeFont) -> float:
    return float(font.getlength(text))


def break_balanced_lines(words: Sequence[str], max_lines: int, max_width: float,
                         font: ImageFont.FreeTypeFont) -> list[str] | None:
    """Split words into <= max_lines lines whose widest line fits max_width; most balanced split wins."""
    words = list(words)
    if not words:
        return None
    best: tuple[tuple[float, float], list[str]] | None = None
    for n in range(1, min(max_lines, len(words)) + 1):
        for cuts in combinations(range(1, len(words)), n - 1):
            bounds = (0, *cuts, len(words))
            lines = [" ".join(words[a:b]) for a, b in zip(bounds, bounds[1:])]
            widths = [_measure(line, font) for line in lines]
            if max(widths) > max_width:
                continue
            score = (max(widths), max(widths) - min(widths))
            if best is None or score < best[0]:
                best = (score, lines)
    return None if best is None else best[1]


def fit_big_name(name: str, max_width: float = CANVAS_W - 2 * NAME_MARGIN_X,
                 max_lines: int = TITLE_MAX_LINES,
                 sizes: Iterable[int] = TITLE_SIZES) -> tuple[list[str], int, ImageFont.FreeTypeFont]:
    """Largest Cinzel size at which the name fits in <= max_lines balanced lines."""
    words = re.sub(r"\s+", " ", str(name or "")).strip().split(" ")
    if not words or not any(words):
        raise ValueError("big name is empty")
    sizes = list(sizes)
    for size in sizes:
        font = _load_font(size)
        lines = break_balanced_lines(words, max_lines, max_width, font)
        if lines:
            return lines, size, font
    # Last resort: hard-wrap at the smallest size.
    size = sizes[-1]
    font = _load_font(size)
    lines, current = [], ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if current and _measure(candidate, font) > max_width:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines[:max_lines], size, font


def big_name(item: dict[str, Any], override: str = "") -> str:
    """The big name: explicit override, else the story topic, else the title (question marks dropped)."""
    qa = item.get("qa") or {}
    raw = str(override or qa.get("story_topic") or qa.get("story_name") or item.get("title") or "")
    raw = re.sub(r"\s+", " ", raw).strip(" ?!.")
    words = raw.split(" ")
    if len(words) > 5:
        raw = " ".join(words[:5])
    return raw.upper()


def compute_layout(name_lines: Sequence[str], name_size: int, font: ImageFont.FreeTypeFont,
                   signature: str = "") -> CoverLayout:
    """Geometry of the clean cover.  The name is set cap-to-cap (tight poster leading)."""
    bbox = font.getbbox("H")                  # relative to the ascender line: (x0, cap_top, x1, baseline)
    cap_top, cap_h = int(bbox[1]), int(bbox[3] - bbox[1])
    step = int(round(cap_h * 1.08))           # cap-to-cap distance
    count = len(name_lines)
    name_top = NAME_TOP
    name_bottom = name_top + (count - 1) * step + cap_h
    rule = (CANVAS_W // 2 - 80, name_bottom + 26, CANVAS_W // 2 + 80, name_bottom + 29)
    photo_top = max(PHOTO_MIN_TOP, rule[3] + PHOTO_GAP)
    photo = (NAME_MARGIN_X, photo_top, CANVAS_W - NAME_MARGIN_X, PHOTO_BOTTOM)
    if photo[3] - photo[1] < 420:
        raise ValueError("the big name leaves no room for the real image")
    frame = (FRAME_INSET, FRAME_INSET, CANVAS_W - FRAME_INSET, CANVAS_H - FRAME_INSET)
    plate = (photo[0] + OFFSET_PLATE_SHIFT, photo[1] + OFFSET_PLATE_SHIFT,
             photo[2] + OFFSET_PLATE_SHIFT, photo[3] + OFFSET_PLATE_SHIFT)
    signature_box = (NAME_MARGIN_X, photo[3] + 30, CANVAS_W - NAME_MARGIN_X, photo[3] + 54) if signature else None
    return CoverLayout(
        canvas=(CANVAS_W, CANVAS_H), frame=frame, name_lines=tuple(name_lines), name_size=name_size,
        name_step=step, name_cap_top=cap_top, name_box=(NAME_MARGIN_X, name_top, CANVAS_W - NAME_MARGIN_X, name_bottom),
        rule=rule, photo=photo, plate=plate, signature=signature_box,
    )


# --- Image treatment -----------------------------------------------------------------------
def _duotone(image: Image.Image) -> Image.Image:
    """Crimson-on-paper duotone of the real photo: shadows deep crimson, highlights paper."""
    gray = ImageOps.autocontrast(image.convert("L"), cutoff=1)
    levels = np.arange(256, dtype=np.float64) / 255.0
    stops_t = np.array([0.0, 0.55, 1.0])
    channels = []
    for c in range(3):
        stops_v = np.array([CRIMSON_DEEP[c], CRIMSON[c], PAPER[c]], dtype=np.float64)
        lut = np.interp(levels, stops_t, stops_v).astype(np.uint8)
        channels.append(gray.point(lut.tolist()))
    return Image.merge("RGB", channels)


def _natural(image: Image.Image) -> Image.Image:
    return ImageOps.autocontrast(image.convert("RGB"), cutoff=1)


def cover_crop(image: Image.Image, box: tuple[int, int, int, int], focus: str = "center") -> Image.Image:
    """Centre-crop (cover) the image into the box without distortion."""
    w, h = box[2] - box[0], box[3] - box[1]
    src = image.convert("RGB")
    sw, sh = src.size
    scale = max(w / sw, h / sh)
    nw, nh = max(w, int(round(sw * scale))), max(h, int(round(sh * scale)))
    resized = src.resize((nw, nh), Image.LANCZOS)
    x = (nw - w) // 2
    y = 0 if focus == "top" else (nh - h if focus == "bottom" else (nh - h) // 2)
    return resized.crop((x, y, x + w, y + h))


def _paper(w: int, h: int, seed: int = 7) -> Image.Image:
    rng = np.random.default_rng(seed)
    base = np.array(PAPER, dtype=np.float64).reshape(1, 1, 3)
    grain = rng.normal(0.0, 2.6, size=(h, w, 1))
    return Image.fromarray(np.clip(base + grain, 0, 255).astype(np.uint8), "RGB")


def _draw_tracked(draw: ImageDraw.ImageDraw, cx: int, y: int, text: str, font: ImageFont.FreeTypeFont,
                  fill: tuple[int, int, int], tracking: int) -> int:
    widths = [draw.textlength(ch, font=font) for ch in text]
    total = sum(widths) + tracking * (len(text) - 1)
    x = cx - total / 2
    for ch, w in zip(text, widths):
        draw.text((x, y), ch, font=font, fill=fill)
        x += w + tracking
    return int(round(total))


def render_clean_cover(photo: Image.Image | Path | str | None, name: str, out_path: Path | str,
                       tone: str = "duotone", kicker: str = "", signature: str = "",
                       focus: str = "center", idea: Any = None, layout: Any = None) -> dict[str, Any]:
    """Render the 1080x1920 clean cover: real image + thin frame + big name only.

    ``idea`` (a :class:`cover_ideas.CoverIdea`, owner 2026-12-01: every new video gets a NEW
    composition generated from continuous values, never a template and never a rotation)
    renders through :mod:`cover_ideas`; without it the classic fixed poster is kept for the CLI.
    """
    if idea is not None:
        from cover_ideas import render_idea_cover

        return render_idea_cover(photo, name, out_path, idea, layout)
    name = re.sub(r"\s+", " ", str(name or "")).strip().upper()
    lines, size, font = fit_big_name(name)
    layout = compute_layout(lines, size, font, signature=signature)
    if not layout.inside_grid_safe_zone():
        raise RuntimeError("clean cover layout escapes the TikTok 3:4 grid-safe zone")

    canvas = _paper(CANVAS_W, CANVAS_H, seed=11)
    draw = ImageDraw.Draw(canvas)

    if photo is not None:
        with (Image.open(photo) if not isinstance(photo, Image.Image) else photo) as src:
            treated = _duotone(src) if tone == "duotone" else _natural(src)
        canvas.paste(cover_crop(treated, layout.photo, focus=focus), (layout.photo[0], layout.photo[1]))

    # thin offset plate around the real image, outer hairline poster frame, short crimson rule
    draw.rectangle(layout.plate, outline=CRIMSON, width=HAIRLINE_WIDTH)
    draw.rectangle(layout.frame, outline=HAIRLINE, width=HAIRLINE_WIDTH)
    draw.rectangle(layout.rule, fill=CRIMSON)

    if kicker:
        _draw_tracked(draw, CANVAS_W // 2, NAME_TOP - 68, kicker.upper(),
                      ImageFont.truetype(str(MICRO_FONT_PATH), 26), CRIMSON, 6)
    if signature and layout.signature:
        _draw_tracked(draw, CANVAS_W // 2, layout.signature[1], signature.upper(),
                      ImageFont.truetype(str(MICRO_FONT_PATH), 20), HAIRLINE, 7)

    # the big name: ink caps, centred, drawn last so it sits above every plate edge
    for i, line in enumerate(lines):
        draw.text((CANVAS_W // 2, layout.name_box[1] + i * layout.name_step - layout.name_cap_top),
                  line, font=font, fill=INK, anchor="mt")

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)
    return {
        "cover_path": str(out_path), "name": name, "name_lines": list(lines), "name_size": size,
        "tone": tone, "kicker": kicker, "signature": signature, "canvas": [CANVAS_W, CANVAS_H],
        "layout": {k: (list(v) if isinstance(v, tuple) else v) for k, v in asdict(layout).items()},
        "cover_sha256": sha256_file(out_path),
    }


# --- Video helpers -------------------------------------------------------------------------
def ffmpeg_exe() -> str:
    explicit = os.environ.get("FFMPEG_BIN", "").strip()
    if explicit and Path(explicit).exists():
        return explicit
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg  # type: ignore

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        pass
    raise RuntimeError("ffmpeg was not found (install ffmpeg or imageio-ffmpeg)")


def sha256_file(path: Path | str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"{cmd[0]} failed ({result.returncode}): {result.stderr.strip()[-1500:]}")
    return result


def probe_video(path: Path | str) -> dict[str, Any]:
    """Width/height/fps/frame count/duration + audio presence (ffprobe when available, else OpenCV)."""
    path = str(path)
    ffprobe = shutil.which("ffprobe")
    if ffprobe:
        probe = json.loads(subprocess.check_output([
            ffprobe, "-v", "error", "-count_frames",
            "-show_entries", "stream=codec_type,width,height,r_frame_rate,nb_read_frames:format=duration",
            "-of", "json", path], text=True))
        video = next(s for s in probe["streams"] if s.get("codec_type") == "video")
        num, den = (int(v) for v in str(video["r_frame_rate"]).split("/"))
        info: dict[str, Any] = {
            "width": int(video["width"]), "height": int(video["height"]), "fps": num / den,
            "frames": int(video.get("nb_read_frames") or 0), "duration": float(probe["format"]["duration"]),
            "audio": any(s.get("codec_type") == "audio" for s in probe["streams"]),
        }
        return info
    if cv2 is None:
        raise RuntimeError("neither ffprobe nor OpenCV is available for video QA")
    capture = cv2.VideoCapture(path)
    if not capture.isOpened():
        raise RuntimeError(f"cannot open video: {path}")
    fps = float(capture.get(cv2.CAP_PROP_FPS))
    frames = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
    info = {"width": int(capture.get(cv2.CAP_PROP_FRAME_WIDTH)), "height": int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT)),
            "fps": fps, "frames": frames, "duration": frames / max(1e-6, fps)}
    capture.release()
    info["audio"] = len(audio_pcm(path, seconds=2.0)) > 0
    return info


def audio_pcm(path: Path | str, seconds: float | None = None) -> bytes:
    """Decoded 16-bit mono PCM of the first audio stream (optionally only the first N seconds)."""
    cmd = [ffmpeg_exe(), "-v", "error", "-i", str(path), "-vn", "-sn", "-dn", "-map", "0:a:0"]
    if seconds is not None:
        cmd += ["-t", str(seconds)]
    cmd += ["-ac", "1", "-acodec", "pcm_s16le", "-f", "s16le", "-"]
    try:
        return subprocess.check_output(cmd, stderr=subprocess.DEVNULL)
    except subprocess.CalledProcessError:
        return b""


def audio_md5(path: Path | str) -> str:
    return hashlib.md5(audio_pcm(path)).hexdigest()


def read_frame(path: Path | str, index: int) -> np.ndarray:
    if cv2 is None:
        raise RuntimeError("OpenCV is required for frame-level QA")
    capture = cv2.VideoCapture(str(path))
    if not capture.isOpened():
        raise RuntimeError(f"cannot open video: {path}")
    capture.set(cv2.CAP_PROP_POS_FRAMES, int(index))
    ok, frame = capture.read()
    capture.release()
    if not ok or frame is None:
        raise RuntimeError(f"cannot read frame {index} of {path}")
    return cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)


def frame_diff(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.mean(np.abs(a.astype(np.int16) - b.astype(np.int16))))


def bake_oneframe_cover(video_in: Path | str, cover_path: Path | str, video_out: Path | str,
                        frames: int = ONEFRAME_FRAMES, crf: int = 18) -> None:
    """Replace frames [0, frames) with the cover; every other frame and the audio stream are untouched."""
    frames = max(1, int(frames))
    video_out = Path(video_out)
    video_out.parent.mkdir(parents=True, exist_ok=True)
    graph = (
        f"[0:v]setsar=1[base];[1:v]setsar=1[cov];"
        f"[base][cov]overlay=0:0:enable='lt(n,{frames})':format=yuv420,setsar=1[v]"
    )
    base = [
        ffmpeg_exe(), "-y", "-v", "error",
        "-i", str(video_in), "-i", str(cover_path),
        "-filter_complex", graph,
        "-map", "[v]", "-map", "0:a?", "-c:a", "copy",
        "-c:v", "libx264", "-profile:v", "high", "-level:v", "4.1", "-preset", "medium",
        "-crf", str(crf), "-pix_fmt", "yuv420p",
        "-movflags", "+faststart", "-map_metadata", "-1", "-fflags", "+bitexact",
    ]
    try:
        _run([*base, "-fps_mode", "passthrough", str(video_out)])
    except RuntimeError as exc:
        if "fps_mode" not in str(exc):
            raise
        print(f"::warning title=FFMPEG WITHOUT FPS_MODE::{str(exc)[:200]} — retrying without frame-rate passthrough.",
              flush=True)
        _run([*base, str(video_out)])


def verify_oneframe(video_in: Path | str, video_out: Path | str, cover_path: Path | str,
                    frames: int = ONEFRAME_FRAMES, cover_tolerance: float = 14.0,
                    live_tolerance: float = 10.0) -> dict[str, Any]:
    """Prove the trick: same frame count/duration, identical audio, cover on frame 0 only."""
    before, after = probe_video(video_in), probe_video(video_out)
    failures: list[str] = []
    if (before["width"], before["height"]) != (after["width"], after["height"]):
        failures.append(f"canvas changed: {before['width']}x{before['height']} -> {after['width']}x{after['height']}")
    if (after["width"], after["height"]) != (CANVAS_W, CANVAS_H):
        failures.append(f"not a 9:16 {CANVAS_W}x{CANVAS_H} TikTok canvas: {after['width']}x{after['height']}")
    if before["frames"] and after["frames"] != before["frames"]:
        failures.append(f"frame count changed: {before['frames']} -> {after['frames']}")
    if abs(before["fps"] - after["fps"]) > 0.01 or abs(after["fps"] - FPS) > 0.01:
        failures.append(f"fps changed: {before['fps']} -> {after['fps']}")
    if abs(before["duration"] - after["duration"]) > 1.0 / FPS:
        failures.append(f"duration changed: {before['duration']:.3f} -> {after['duration']:.3f}")
    if not before["audio"] or not after["audio"]:
        failures.append("audio stream missing")
    audio_before, audio_after = audio_md5(video_in), audio_md5(video_out)
    if audio_before != audio_after:
        failures.append("audio stream is not identical to the master story")

    with Image.open(cover_path) as img:
        cover = np.asarray(img.convert("RGB").resize((CANVAS_W, CANVAS_H)))
    out0 = read_frame(video_out, 0)
    d_cover = frame_diff(out0, cover)
    d_live = frame_diff(read_frame(video_out, frames), read_frame(video_in, frames))
    d_master0 = frame_diff(out0, read_frame(video_in, 0))
    if d_cover > cover_tolerance:
        failures.append(f"frame 0 does not match the clean cover (MAD {d_cover:.2f})")
    if d_live > live_tolerance:
        failures.append(f"first live frame drifted (MAD {d_live:.2f})")
    if not d_cover + 8.0 < d_master0:
        failures.append(f"frame 0 was not visibly replaced (cover MAD {d_cover:.2f} vs master MAD {d_master0:.2f})")
    if frames >= 2 and frame_diff(read_frame(video_out, frames - 1), cover) > cover_tolerance:
        failures.append(f"frame {frames - 1} should still carry the cover")

    report = {
        "master": before, "tiktok": after,
        "cover_frames": frames, "cover_seconds": round(frames / FPS, 4),
        "frame0_vs_cover_mad": round(d_cover, 3), "first_live_frame_mad": round(d_live, 3),
        "frame0_vs_master_frame0_mad": round(d_master0, 3),
        "audio_md5_master": audio_before, "audio_md5_tiktok": audio_after,
        "audio_identical": audio_before == audio_after,
        "live_video_starts_at_seconds": round(frames / FPS, 4), "audio_starts_at_seconds": 0.0,
        "thumbnail_offset_ms": ONEFRAME_THUMBNAIL_OFFSET_MS,
        "tiktok_asset_sha256": sha256_file(video_out),
        "verified": not failures, "failures": failures,
    }
    if failures:
        raise RuntimeError("ONE-FRAME COVER QA failed: " + "; ".join(failures))
    return report


def proof_sheet(video_out: Path | str, out_path: Path | str, frames: int = ONEFRAME_FRAMES) -> None:
    """Side-by-side evidence: frame 0 (the cover) next to the first live frame."""
    out0 = Image.fromarray(read_frame(video_out, 0))
    live = Image.fromarray(read_frame(video_out, frames))
    h = 960
    w = CANVAS_W * h // CANVAS_H
    a = out0.resize((w, h), Image.LANCZOS)
    b = live.resize((w, h), Image.LANCZOS)
    sheet = Image.new("RGB", (w * 2 + 36, h + 60), PAPER)
    sheet.paste(a, (12, 48))
    sheet.paste(b, (w + 24, 48))
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.truetype(str(MICRO_FONT_PATH), 18)
    draw.text((12, 14), "FRAME 0 · 0.000 s · THE COVER (thumbnailOffset 0)", font=font, fill=INK)
    draw.text((w + 24, 14), f"FRAME {frames} · {frames / FPS:.3f} s · LIVE STORY + SOUND", font=font, fill=INK)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, quality=92)


# --- Photo selection ----------------------------------------------------------------------
def _sharpness(path: Path | str) -> float:
    if cv2 is None:
        return 1.0
    img = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
    if img is None:
        return -1.0
    img = cv2.resize(img, (512, max(1, int(512 * img.shape[0] / max(1, img.shape[1])))))
    return float(cv2.Laplacian(img, cv2.CV_64F).var())


def choose_photo(item: dict[str, Any], video: Path | str | None, work_dir: Path | str, mode: str = "auto",
                 frame_at: float = 1.0, photo_override: Path | str = "",
                 exclude_photo_sha256: set[str] | None = None) -> tuple[Path, dict[str, Any]]:
    """Pick the REAL image: the sharpest sourced archival photo of the story, else a real story frame.

    ``exclude_photo_sha256`` holds the real images already used as covers of previous
    stories: owner policy (2026-12-01) is one NEW miniature per NEW video, so a photo
    that already illustrated an older cover is never reused while another one exists.
    A real frame of the new story is a new image by construction.
    """
    excluded = {str(x) for x in (exclude_photo_sha256 or ()) if x}
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    if photo_override:
        path = Path(photo_override)
        if not path.exists():
            raise FileNotFoundError(path)
        return path, {"photo_mode": "explicit", "photo_path": str(path), "photo_source_url": None}

    qa = item.get("qa") or {}
    manifest_path = Path(str(qa.get("source_manifest") or ""))
    if mode in {"auto", "manifest"} and manifest_path.exists():
        rows = json.loads(manifest_path.read_text(encoding="utf-8")).get("archival_images") or []
        candidates = []
        for row in rows:
            path = Path(str(row.get("path") or ""))
            source = str(row.get("source_url") or "")
            if not path.exists() or EXCLUDED_PHOTO_SOURCES.search(source) or EXCLUDED_PHOTO_SOURCES.search(path.name):
                continue
            try:
                with Image.open(path) as probe:
                    if min(probe.size) < 500:
                        continue
            except Exception:
                continue
            score = _sharpness(path)
            if score >= 0:
                digest = sha256_file(path)
                if digest in excluded:
                    continue
                candidates.append((score, path, source, digest))
        if candidates:
            score, path, source, digest = max(candidates, key=lambda c: c[0])
            return path, {"photo_mode": "manifest", "photo_source_url": source, "photo_path": str(path),
                          "sharpness": round(score, 1), "photo_sha256": digest}
        if mode == "manifest":
            raise RuntimeError("no usable sourced archival photo for the clean cover")

    if video is None or cv2 is None:
        raise RuntimeError("OpenCV is required to cut a real frame for the clean cover")
    capture = cv2.VideoCapture(str(video))
    if not capture.isOpened():
        raise RuntimeError(f"cannot open story video: {video}")
    capture.set(cv2.CAP_PROP_POS_MSEC, max(0.0, float(frame_at)) * 1000.0)
    ok, frame = capture.read()
    capture.release()
    if not ok or frame is None:
        raise RuntimeError(f"cannot cut a real frame at {frame_at}s from {video}")
    frame_path = work_dir / "tiktok_oneframe_photo.jpg"
    cv2.imwrite(str(frame_path), frame, [cv2.IMWRITE_JPEG_QUALITY, 96])
    return frame_path, {"photo_mode": "frame", "photo_frame_seconds": float(frame_at), "photo_path": str(frame_path),
                        "photo_sha256": sha256_file(frame_path)}


def oneframe_policy() -> dict[str, Any]:
    return {
        "cover_frames": ONEFRAME_FRAMES, "cover_frame_index": ONEFRAME_FRAME_INDEX,
        "cover_seconds": round(ONEFRAME_SECONDS, 4), "thumbnail_offset_ms": ONEFRAME_THUMBNAIL_OFFSET_MS,
        "live_video_starts_at_seconds": round(ONEFRAME_SECONDS, 4), "audio_starts_at_seconds": 0.0,
        "style": "Sunny Day clean cover: real image + thin frame + big name only",
    }


def choose_image(idea: Any, item: dict[str, Any], video: Path | str, work_dir: Path, mode: str,
                 photo_override: Path | str, excluded_photos: set[str], ai_images: bool) -> tuple[Path, dict[str, Any]]:
    """The real image of the cover: sourced archival photo or, when the idea says so, an AI-generated period
    photograph (owner: "add AI, but keep the method").  Falls back to the archival photo when no engine answers."""
    if ai_images and idea.image_source_name() == "ai" and not photo_override:
        from cover_ai_image import generate_cover_image

        qa = item.get("qa") or {}
        result = generate_cover_image(str(qa.get("story_topic") or ""), str(item.get("title") or ""),
                                      Path(work_dir) / "ai" / "cover_ai.jpg")
        if result:
            path = Path(result["path"])
            digest = sha256_file(path)
            if digest not in excluded_photos:
                return path, {"photo_mode": "ai", "photo_source_url": None, "photo_path": str(path),
                              "photo_sha256": digest, "ai_engine": result["engine"]}
            print("[NAPOLEON COVER AI] image already used before -> sourced archival photo", flush=True)
    return choose_photo(item, video, Path(work_dir) / "photo", mode=mode, photo_override=photo_override,
                        exclude_photo_sha256=excluded_photos)


def prepare_tiktok_oneframe_asset(item: dict[str, Any], video: Path | str, work_dir: Path | str,
                                  name: str = "", photo_mode: str = "auto", tone: str = "duotone",
                                  kicker: str = "", signature: str = "", frames: int = ONEFRAME_FRAMES,
                                  verify: bool = True, photo: Path | str = "",
                                  exclude_photo_sha256: set[str] | None = None,
                                  exclude_cover_sha256: set[str] | None = None,
                                  cover_seed: str = "", avoid_ideas: list[dict] | None = None,
                                  ai_images: bool = False) -> tuple[Path, dict[str, Any]]:
    """Render the clean cover, bake it into frame 0 of a TikTok-only copy, and verify the trick.

    One NEW miniature per NEW video: photos already used by older covers are skipped, and
    if a rendered cover would still be byte-identical to an older one the next real image
    of the story is used instead.

    One NEW idea per NEW video (owner, 2026-12-01): with ``cover_seed`` (the story id) the
    composition is generated from continuous values by :mod:`cover_ideas` — structure, name
    position, alignment, coloured rule, red, zoom, frame, letter size, ornaments — seeded by
    the story and its real photo, and never close to the ``avoid_ideas`` of recent covers.
    The classic fixed poster is only the fallback if no valid idea can be composed.

    Image source (owner, 2026-12-01: "add AI, but keep the method"): the idea decides continuously
    between the sourced archival photo and an AI-generated period photograph (``ai_images``);
    both go through the identical treatment, paper, frame and big name.
    """
    video = Path(video)
    work_dir = Path(work_dir)
    excluded_photos = {str(x) for x in (exclude_photo_sha256 or ()) if x}
    excluded_covers = {str(x) for x in (exclude_cover_sha256 or ()) if x}
    avoid = [x for x in (avoid_ideas or []) if isinstance(x, dict) and x]
    used_ideas: list[dict] = []
    for _attempt in range(8):
        cover_path = work_dir / "tiktok_oneframe_cover.png"
        big = big_name(item, name)
        classic_kwargs = dict(tone=tone, kicker=kicker, signature=signature)
        if cover_seed:
            from cover_ideas import compose_idea

            try:
                idea, idea_layout = compose_idea(f"{cover_seed}|{_attempt}", big, avoid=avoid + used_ideas)
            except (ValueError, RuntimeError) as exc:
                print(f"[NAPOLEON COVER IDEA] generated idea failed ({exc}); using the classic poster", flush=True)
                chosen, photo_report = choose_photo(item, video, work_dir / "photo", mode=photo_mode, photo_override=photo,
                                                    exclude_photo_sha256=excluded_photos)
                cover_report = render_clean_cover(chosen, big, cover_path, **classic_kwargs)
            else:
                chosen, photo_report = choose_image(idea, item, video, work_dir, photo_mode, photo, excluded_photos, ai_images)
                cover_report = render_clean_cover(chosen, big, cover_path, idea=idea, layout=idea_layout)
        else:
            chosen, photo_report = choose_photo(item, video, work_dir / "photo", mode=photo_mode, photo_override=photo,
                                                exclude_photo_sha256=excluded_photos)
            cover_report = render_clean_cover(chosen, big, cover_path, **classic_kwargs)
        if cover_report.get("idea"):
            used_ideas.append(cover_report["idea"])
        if cover_report["cover_sha256"] not in excluded_covers:
            break
        if photo_report.get("photo_mode") != "manifest":
            raise RuntimeError("clean cover is byte-identical to an older miniature and no other real image exists")
        excluded_photos.add(str(photo_report.get("photo_sha256") or sha256_file(chosen)))
    else:
        raise RuntimeError("every sourced archival photo of this story already illustrated an older cover")
    out_path = work_dir / f"{video.stem}-tiktok-oneframe.mp4"
    bake_oneframe_cover(video, cover_path, out_path, frames=frames)
    report: dict[str, Any] = {
        **oneframe_policy(), **photo_report, "cover": cover_report,
        "master_asset": str(video), "master_asset_sha256": sha256_file(video),
        "tiktok_asset": str(out_path), "prepared_at_utc": dt.datetime.now(UTC).isoformat(),
    }
    if verify:
        report["verification"] = verify_oneframe(video, out_path, cover_path, frames=frames)
        try:
            proof_sheet(out_path, work_dir / "tiktok_oneframe_proof.jpg", frames=frames)
        except Exception as exc:  # evidence only
            report["proof_warning"] = str(exc)[:200]
    (work_dir / "tiktok_oneframe_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return out_path, report


# --- CLI -----------------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="TikTok one-frame clean cover (Sunny Day style)")
    parser.add_argument("--video", help="master 9:16 story MP4")
    parser.add_argument("--plan", help="NAPOLEON VVS plan.json (title/topic/photo come from it)")
    parser.add_argument("--name", default="", help="big name override (default: story topic)")
    parser.add_argument("--photo", default="", help="real image for the cover (default: sourced archival photo)")
    parser.add_argument("--photo-mode", default="auto", choices=["auto", "manifest", "frame"])
    parser.add_argument("--frame-at", type=float, default=1.0)
    parser.add_argument("--tone", default="duotone", choices=["duotone", "natural"])
    parser.add_argument("--kicker", default="")
    parser.add_argument("--signature", default="")
    parser.add_argument("--frames", type=int, default=ONEFRAME_FRAMES)
    parser.add_argument("--out", default="", help="TikTok MP4 output path")
    parser.add_argument("--cover-out", default="", help="also export the cover image here")
    parser.add_argument("--out-dir", default="", help="directory for cover/report/proof/output")
    parser.add_argument("--cover-only", action="store_true", help="render the cover without touching a video")
    parser.add_argument("--no-verify", action="store_true")
    args = parser.parse_args(argv)

    item: dict[str, Any] = {}
    if args.plan:
        plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
        item = dict(plan.get("item") or {})
        args.video = args.video or str(item.get("asset_local_path") or "")
    video = Path(args.video) if args.video else None
    if video is None and not (args.cover_only and args.photo and args.name):
        parser.error("--video (or --plan) is required")
    out_dir = Path(args.out_dir) if args.out_dir else (video.parent / "tiktok_oneframe" if video else Path("tiktok_oneframe"))
    out_dir.mkdir(parents=True, exist_ok=True)

    photo, photo_report = choose_photo(item, video, out_dir / "photo", mode=args.photo_mode,
                                       frame_at=args.frame_at, photo_override=args.photo)
    cover_path = out_dir / "tiktok_oneframe_cover.png"
    cover_report = render_clean_cover(photo, big_name(item, args.name), cover_path, tone=args.tone,
                                      kicker=args.kicker, signature=args.signature)
    report: dict[str, Any] = {**oneframe_policy(), **photo_report, "cover": cover_report}
    if args.cover_out:
        Path(args.cover_out).parent.mkdir(parents=True, exist_ok=True)
        Image.open(cover_path).save(args.cover_out, quality=95)
        report["cover_export"] = str(Path(args.cover_out))

    if not args.cover_only:
        assert video is not None
        out_path = Path(args.out) if args.out else out_dir / f"{video.stem}-tiktok-oneframe.mp4"
        bake_oneframe_cover(video, cover_path, out_path, frames=args.frames)
        report.update({"master_asset": str(video), "master_asset_sha256": sha256_file(video), "tiktok_asset": str(out_path)})
        if not args.no_verify:
            report["verification"] = verify_oneframe(video, out_path, cover_path, frames=args.frames)
            proof_sheet(out_path, out_dir / "tiktok_oneframe_proof.jpg", frames=args.frames)
    (out_dir / "tiktok_oneframe_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

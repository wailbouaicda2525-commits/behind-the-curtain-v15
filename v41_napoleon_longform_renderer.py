"""V41 NAPOLEON PREMIUM — narration-driven editorial documentary renderer.

Art direction: contemporary editorial/museum graphics, authentic sourced imagery,
warm ivory + oxblood + charcoal, quiet typography and deliberate motion. Every
10–15 second scene arrives from the Visual Director with its own narration beat,
media provenance and layout; no round-robin picture slideshow and no stock flash.
"""
from __future__ import annotations

import hashlib
import math
import os
import re
import subprocess
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

import cv2
import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
W, H, FPS = 1920, 1080, 24
X264_PRESET = os.environ.get("V41_NAPOLEON_X264_PRESET", "fast")
X264_CRF = os.environ.get("V41_NAPOLEON_CRF", "17")
ROOT = os.path.dirname(__file__)
FONT_DISPLAY = os.path.join(ROOT, "fonts", "Montserrat-Black.ttf")
FONT_BOLD = os.path.join(ROOT, "fonts", "Montserrat-Bold.ttf")
FONT_GROTESK = os.path.join(ROOT, "fonts", "SpaceGrotesk-Var.ttf")
FONT_MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"

# PIL/RGB palette. BGR conversions happen only at the numpy boundary.
IVORY = (240, 236, 226)
PAPER = (218, 210, 193)
WHITE = (250, 248, 242)
MUTED = (151, 153, 151)
ACCENT = (190, 73, 49)       # oxblood / vermilion
GOLD = (184, 151, 91)
INK = (16, 18, 19)
CHARCOAL = (23, 25, 26)


def _font(path: str, size: int) -> ImageFont.FreeTypeFont:
    candidates = [path, FONT_GROTESK, "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
    for candidate in candidates:
        if os.path.exists(candidate):
            return ImageFont.truetype(candidate, max(8, int(size)))
    return ImageFont.load_default()


def _bgr(rgb: Tuple[int, int, int]) -> Tuple[int, int, int]:
    return int(rgb[2]), int(rgb[1]), int(rgb[0])


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def _smooth(value: float) -> float:
    x = _clamp01(value)
    return x * x * (3.0 - 2.0 * x)


def _clean(value: Any, limit: int = 160) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def _wrap_lines(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, width: int) -> List[str]:
    words = _clean(text, 500).split()
    if not words:
        return []
    lines: List[str] = []
    line = words[0]
    for word in words[1:]:
        candidate = f"{line} {word}"
        if draw.textlength(candidate, font=font) <= width:
            line = candidate
        else:
            lines.append(line)
            line = word
    lines.append(line)
    return lines


def _fit_text(text: str, path: str, max_size: int, min_size: int, width: int, max_lines: int = 2) -> Tuple[ImageFont.FreeTypeFont, List[str], int]:
    dummy = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    for size in range(max_size, min_size - 1, -2):
        font = _font(path, size)
        lines = _wrap_lines(dummy, text, font, width)
        if len(lines) <= max_lines and all(dummy.textlength(line, font=font) <= width for line in lines):
            return font, lines, size
    font = _font(path, min_size)
    lines = _wrap_lines(dummy, text, font, width)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        while lines[-1] and dummy.textlength(lines[-1] + "…", font=font) > width:
            lines[-1] = lines[-1][:-1]
        lines[-1] = lines[-1].rstrip(" ,.;:-") + "…"
    return font, lines, min_size


def _draw_tracked(draw: ImageDraw.ImageDraw, xy: Tuple[float, float], text: str,
                  font: ImageFont.FreeTypeFont, fill: Tuple[int, ...], tracking: int = 2) -> float:
    x, y = xy
    for char in _clean(text).upper():
        draw.text((x, y), char, font=font, fill=fill)
        x += draw.textlength(char, font=font) + tracking
    return x


def _alpha_comp_bgra(frame: np.ndarray, overlay: np.ndarray, x: int = 0, y: int = 0,
                     opacity: float = 1.0) -> np.ndarray:
    if overlay is None or opacity <= 0.001:
        return frame
    h, w = overlay.shape[:2]
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(frame.shape[1], x + w), min(frame.shape[0], y + h)
    if x1 <= x0 or y1 <= y0:
        return frame
    ov = overlay[y0 - y:y1 - y, x0 - x:x1 - x].copy()
    if opacity < 0.999:
        ov[:, :, 3] = np.clip(ov[:, :, 3].astype(np.float32) * opacity, 0, 255).astype(np.uint8)
    alpha = ov[:, :, 3:4].astype(np.float32) / 255.0
    roi = frame[y0:y1, x0:x1].astype(np.float32)
    frame[y0:y1, x0:x1] = np.clip(ov[:, :, :3] * alpha + roi * (1.0 - alpha), 0, 255).astype(np.uint8)
    return frame


def _to_bgra(image: Image.Image) -> np.ndarray:
    return cv2.cvtColor(np.asarray(image.convert("RGBA")), cv2.COLOR_RGBA2BGRA)


@lru_cache(maxsize=1)
def _dark_canvas() -> np.ndarray:
    yy = np.linspace(0, 1, H, dtype=np.float32)[:, None]
    xx = np.linspace(0, 1, W, dtype=np.float32)[None, :]
    base = np.zeros((H, W, 3), dtype=np.float32)
    base[:, :, 0] = 19 + 4 * (1 - yy) + 2 * xx
    base[:, :, 1] = 18 + 3 * (1 - yy) + xx
    base[:, :, 2] = 17 + 2 * (1 - yy)
    rng = np.random.default_rng(4104)
    grain = rng.normal(0, 0.8, (H // 4, W // 4)).astype(np.float32)
    grain = cv2.resize(grain, (W, H), interpolation=cv2.INTER_LINEAR)
    return np.clip(base + grain[:, :, None], 0, 255).astype(np.uint8)


@lru_cache(maxsize=1)
def _vignette() -> np.ndarray:
    small_y, small_x = np.mgrid[-1:1:270j, -1:1:480j].astype(np.float32)
    radius = np.sqrt((small_x * 0.84) ** 2 + small_y ** 2)
    mask = 1.0 - 0.17 * np.clip((radius - 0.38) / 0.90, 0, 1) ** 1.5
    return cv2.resize(mask, (W, H), interpolation=cv2.INTER_LINEAR)[:, :, None]


def _grade_archive(frame: np.ndarray) -> np.ndarray:
    if frame is None or frame.size == 0:
        return _dark_canvas().copy()
    arr = frame.astype(np.float32)
    luma = arr[:, :, 0] * 0.114 + arr[:, :, 1] * 0.587 + arr[:, :, 2] * 0.299
    arr = arr * 0.80 + luma[:, :, None] * 0.20
    arr = (arr - 122.0) * 1.055 + 122.0
    arr[:, :, 0] *= 0.97
    arr[:, :, 2] *= 1.025
    return np.clip(arr, 0, 255).astype(np.uint8)


def _cover_crop(image: np.ndarray | None, width: int, height: int, zoom: float = 1.0,
                pan_x: float = 0.0, pan_y: float = 0.0) -> np.ndarray:
    if image is None or image.size == 0:
        return np.full((height, width, 3), _bgr(INK), dtype=np.uint8)
    ih, iw = image.shape[:2]
    scale = max(width / max(1, iw), height / max(1, ih)) * max(1.0, zoom)
    rw, rh = max(width, int(math.ceil(iw * scale))), max(height, int(math.ceil(ih * scale)))
    resized = cv2.resize(image, (rw, rh), interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC)
    max_x, max_y = rw - width, rh - height
    x0 = int(max_x * _clamp01(0.5 + float(pan_x) * 0.46))
    y0 = int(max_y * _clamp01(0.5 + float(pan_y) * 0.46))
    return resized[y0:y0 + height, x0:x0 + width].copy()


def _fit_archive(frame: np.ndarray) -> np.ndarray:
    """Geometry-safe full-screen archive, with restrained museum wings for 4:3 film."""
    if frame is None or frame.size == 0:
        return _dark_canvas().copy()
    ih, iw = frame.shape[:2]
    aspect = iw / max(1, ih)
    if 1.28 <= aspect <= 2.15:
        return _cover_crop(frame, W, H)
    bg = _cover_crop(frame, W, H)
    bg = cv2.GaussianBlur(bg, (0, 0), 28)
    bg = np.clip(bg.astype(np.float32) * 0.30, 0, 255).astype(np.uint8)
    scale = min(W / iw, H / ih)
    fg = cv2.resize(frame, (int(iw * scale), int(ih * scale)), interpolation=cv2.INTER_AREA)
    x, y = (W - fg.shape[1]) // 2, (H - fg.shape[0]) // 2
    bg[y:y + fg.shape[0], x:x + fg.shape[1]] = fg
    return bg


def _archive_plate(image: np.ndarray | None, progress: float, seed: int, moving_still: bool) -> np.ndarray:
    if image is None:
        return _dark_canvas().copy()
    if not moving_still:
        return _grade_archive(_fit_archive(image))
    p = _smooth(progress)
    direction = -1 if seed % 2 else 1
    zoom = 1.015 + 0.038 * p
    pan_x = direction * (p - 0.5) * 0.16
    pan_y = ((seed % 3) - 1) * (p - 0.5) * 0.10
    ih, iw = image.shape[:2]
    if iw / max(1, ih) < 1.28 or iw / max(1, ih) > 2.15:
        # Preserve historic 4:3/portrait geometry; animate only a very gentle drift.
        return _grade_archive(_fit_archive(image))
    return _grade_archive(_cover_crop(image, W, H, zoom=zoom, pan_x=pan_x, pan_y=pan_y))


def _paste_cover(canvas: np.ndarray, image: np.ndarray | None, box: Tuple[int, int, int, int],
                 progress: float = 0.0, seed: int = 0) -> None:
    x, y, width, height = box
    if image is None:
        cv2.rectangle(canvas, (x, y), (x + width, y + height), _bgr((31, 32, 31)), -1)
        return
    p = _smooth(progress)
    plate = _cover_crop(image, width, height, zoom=1.01 + 0.035 * p,
                        pan_x=(-1 if seed % 2 else 1) * (p - 0.5) * 0.12)
    canvas[y:y + height, x:x + width] = _grade_archive(plate)


def _clip_info(item: Any) -> Dict[str, Any]:
    return dict(item) if isinstance(item, dict) else {"path": str(item), "source": "archive", "is_archival": True}


def _source_label(info: Dict[str, Any]) -> str:
    source = _clean(info.get("source") or "ARCHIVE", 42).replace("_", " ").upper()
    if info.get("media_type") == "map":
        return f"CARTOGRAPHIC CONTEXT / {source}"[:76]
    if info.get("reconstruction") or "reconstruction" in source.lower():
        return f"DISCLOSED RECONSTRUCTION / {source}"[:76]
    if info.get("contextual"):
        kind = "SOURCE FILM" if info.get("media_type") == "video" else "SOURCE IMAGE"
        return f"{kind} / {source}"[:76]
    if info.get("is_archival"):
        return f"AUTHENTIC ARCHIVE / {source}"[:76]
    if info.get("exact_story"):
        return f"VERIFIED EVENT FOOTAGE / {source}"[:76]
    return f"CONTEXT FOOTAGE / {source}"[:76]


def _word_fields(word: Dict[str, Any], speech_off: float) -> Tuple[str, float, float]:
    text = str(word.get("w", word.get("word", ""))).strip()
    start = float(word.get("s", word.get("t0", word.get("start", 0.0)))) + speech_off
    end = float(word.get("e", word.get("t1", word.get("end", start + 0.24)))) + speech_off
    return text, start, max(start + 0.04, end)


def _caption_cues(words: Sequence[Dict[str, Any]], speech_off: float = 2.0) -> List[Dict[str, Any]]:
    cues: List[Dict[str, Any]] = []
    buf: List[Dict[str, Any]] = []
    for raw in words or []:
        text, start, end = _word_fields(raw, speech_off)
        if not text:
            continue
        buf.append({"text": text, "start": start, "end": end})
        if len(buf) >= 7 or re.search(r"[.!?]$", text) or (re.search(r"[,;:]$", text) and len(buf) >= 5):
            cues.append({"start": buf[0]["start"], "end": buf[-1]["end"] + 0.10, "words": buf})
            buf = []
    if buf:
        cues.append({"start": buf[0]["start"], "end": buf[-1]["end"] + 0.10, "words": buf})
    for i in range(len(cues) - 1):
        cues[i]["end"] = min(cues[i]["end"], cues[i + 1]["start"] - 0.01)
    return cues


def _split_two_lines(tokens: Sequence[str]) -> List[List[str]]:
    if len(tokens) <= 4:
        return [list(tokens)]
    best_cut = max(1, len(tokens) // 2)
    best_diff = 10**9
    for i in range(2, len(tokens)):
        left = sum(len(x) for x in tokens[:i]) + i - 1
        right = sum(len(x) for x in tokens[i:]) + len(tokens[i:]) - 1
        if abs(left - right) < best_diff:
            best_cut, best_diff = i, abs(left - right)
    return [list(tokens[:best_cut]), list(tokens[best_cut:])]


class CaptionCache:
    """Quiet long-form captions: sentence case, small type, no Shorts-style karaoke box.

    Normal productions pass Edge-TTS word timestamps. A separately voiced trailer
    can instead supply exact phrase cues measured from each decoded audio segment;
    those cues stay whole rather than simulating word-by-word karaoke timing.
    """
    def __init__(self, words: Sequence[Dict[str, Any]], speech_off: float = 2.0,
                 exact_cues: Sequence[Dict[str, Any]] | None = None):
        self.exact_cues = exact_cues is not None
        if exact_cues is not None:
            self.cues = []
            for raw in exact_cues:
                start = float(raw["start"])
                end = max(start + 0.04, float(raw["end"]))
                tokens = re.findall(r"\S+", _clean(raw.get("text"), 500))
                if not tokens:
                    continue
                self.cues.append({
                    "start": start, "end": end,
                    "words": [{"text": token, "start": start, "end": end} for token in tokens],
                })
        else:
            self.cues = _caption_cues(words, speech_off)
        self.cache: Dict[Tuple[int, int], np.ndarray] = {}

    def active(self, t: float) -> Tuple[np.ndarray | None, bool]:
        ci = next((i for i, cue in enumerate(self.cues) if cue["start"] <= t <= cue["end"]), -1)
        if ci < 0:
            return None, False
        cue = self.cues[ci]
        ai = -1 if self.exact_cues else max(0, sum(1 for word in cue["words"] if t >= word["start"] - 0.025) - 1)
        key = (ci, ai)
        if key in self.cache:
            return self.cache[key], True
        tokens = [word["text"] for word in cue["words"]]
        lines = _split_two_lines(tokens)
        dummy = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
        size = 42
        while size > 30:
            font = _font(FONT_BOLD, size)
            if max(dummy.textlength(" ".join(line), font=font) for line in lines) <= 1450:
                break
            size -= 2
        font = _font(FONT_BOLD, size)
        line_h = int(size * 1.28)
        image = Image.new("RGBA", (W, line_h * len(lines) + 18), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image, "RGBA")
        token_index = 0
        for row, line in enumerate(lines):
            widths = [draw.textlength(token, font=font) for token in line]
            gap = draw.textlength(" ", font=font)
            x = (W - sum(widths) - gap * max(0, len(line) - 1)) / 2
            y = 4 + row * line_h
            for token, token_width in zip(line, widths):
                color = GOLD + (255,) if token_index == ai else WHITE + (248,)
                draw.text((x, y + 3), token, font=font, fill=(0, 0, 0, 190), stroke_width=4, stroke_fill=(0, 0, 0, 190))
                draw.text((x, y), token, font=font, fill=color, stroke_width=1, stroke_fill=(5, 7, 8, 230))
                x += token_width + gap
                token_index += 1
        arr = _to_bgra(image)
        self.cache[key] = arr
        return arr, True


def _chapter_number(ev: Dict[str, Any]) -> int:
    if ev.get("chapter_index") is not None:
        return int(ev.get("chapter_index")) + 1
    match = re.search(r"CH\s*(\d+)", str(ev.get("display_date") or ""), re.I)
    return int(match.group(1)) if match else 1


def _scene_overlay(scene: Dict[str, Any], ev: Dict[str, Any], script: Dict[str, Any]) -> np.ndarray:
    layout = scene.get("layout", "archive")
    image = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image, "RGBA")
    idx = int(scene.get("index", 0)) + 1
    mono16, mono19 = _font(FONT_MONO, 16), _font(FONT_MONO, 19)
    entities = scene.get("entities") or []
    subject = entities[0] if entities else _clean(script.get("chapter_title"), 54)

    if layout != "archive":
        labels = {
            "document": "DOCUMENT EVIDENCE", "editorial": "THE ARCHIVE, EXAMINED",
            "portrait": "PERSON IN THE RECORD", "split": "TWO SIDES OF THE RECORD",
            "data": "THE RECORD IN NUMBERS", "map": "LOCATION / CARTOGRAPHIC CONTEXT",
        }
        _draw_tracked(draw, (74, 116), f"{idx:02d} / {labels.get(layout, 'ARCHIVE EDITION')}", mono16, GOLD + (255,), 2)
        draw.line((74, 148, 230, 148), fill=ACCENT + (255,), width=4)

    if layout in {"editorial", "portrait", "document"}:
        x = 1260
        title = _clean(script.get("newspaper_headline") if layout == "document" else subject, 76)
        font, lines, size = _fit_text(title.upper(), FONT_DISPLAY, 54, 34, 570, 3)
        y = 220
        for line in lines:
            draw.text((x, y), line, font=font, fill=IVORY + (255,))
            y += int(size * 1.14)
        draw.line((x, y + 24, x + 88, y + 24), fill=ACCENT + (255,), width=5)
        y += 70
        facts = list(script.get("forensic_lines") or [])[:3]
        if scene.get("years"):
            facts.insert(0, "DATE / " + ", ".join(scene["years"][:2]))
        for fact in facts[:4]:
            f = _font(FONT_GROTESK, 22)
            wrapped = _wrap_lines(draw, _clean(fact, 100), f, 560)[:3]
            for line in wrapped:
                draw.text((x, y), line, font=f, fill=MUTED + (255,))
                y += 31
            y += 24
        caption = _clean(script.get("polaroid_caption") or script.get("forensic_header"), 72).upper()
        draw.rectangle((80, 840, 1190, 842), fill=(255, 255, 255, 55))
        draw.text((82, 865), caption, font=mono16, fill=IVORY + (210,))

    elif layout == "split":
        left = entities[0] if entities else _clean(script.get("split_left_label") or "BEFORE", 24)
        right = entities[1] if len(entities) > 1 else _clean(script.get("split_right_label") or "AFTER", 24)
        for x, text in ((76, left), (960, right)):
            draw.text((x, 848), _clean(text, 30).upper(), font=_font(FONT_BOLD, 25), fill=IVORY + (255,))
        draw.line((76, 900, 1844, 900), fill=(255, 255, 255, 45), width=1)

    elif layout == "data":
        stat = _clean(scene.get("stat") or script.get("climax_stat_big") or ev.get("year"), 28).upper()
        eyebrow = _clean(scene.get("stat_label") or script.get("climax_stat_label") or "FROM THE VERIFIED RECORD", 60).upper()
        _draw_tracked(draw, (104, 268), eyebrow, mono19, GOLD + (255,), 2)
        font, lines, size = _fit_text(stat, FONT_DISPLAY, 172, 82, 900, 2)
        y = 340
        for line in lines:
            draw.text((96, y), line, font=font, fill=IVORY + (255,))
            y += int(size * 1.03)
        draw.line((104, y + 28, 260, y + 28), fill=ACCENT + (255,), width=7)
        sub = _clean(scene.get("stat_sub") or script.get("climax_stat_sub") or subject, 90)
        font2, lines2, size2 = _fit_text(sub.upper(), FONT_BOLD, 35, 24, 850, 3)
        y += 72
        for line in lines2:
            draw.text((104, y), line, font=font2, fill=MUTED + (255,))
            y += int(size2 * 1.28)

    elif layout == "map":
        location = _clean(entities[0] if entities else ev.get("location"), 60).upper()
        draw.rectangle((64, 648, 886, 912), fill=(8, 11, 13, 205))
        _draw_tracked(draw, (104, 690), f"{ev.get('year', '')} / LOCATION STUDY", mono19, GOLD + (255,), 2)
        font, lines, size = _fit_text(location, FONT_DISPLAY, 64, 36, 720, 2)
        y = 742
        for line in lines:
            draw.text((100, y), line, font=font, fill=IVORY + (255,))
            y += int(size * 1.10)
        coords = f"{float(ev.get('lat', 0.0)):.4f} / {float(ev.get('lon', 0.0)):.4f}"
        draw.text((104, 866), coords, font=mono16, fill=MUTED + (255,))
    return _to_bgra(image)


def _map_base(primary: np.ndarray | None, info: Dict[str, Any], progress: float) -> np.ndarray:
    frame = _cover_crop(primary, W, H, zoom=1.02 + 0.02 * _smooth(progress))
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    frame = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    frame = np.clip(frame.astype(np.float32) * np.array([0.68, 0.73, 0.78])[None, None, :], 0, 255).astype(np.uint8)
    if primary is not None and info.get("media_type") == "map":
        ih, iw = primary.shape[:2]
        scale = max(W / iw, H / ih) * (1.02 + 0.02 * _smooth(progress))
        rw, rh = iw * scale, ih * scale
        px = float(info.get("px", iw / 2)) * scale - (rw - W) / 2
        py = float(info.get("py", ih / 2)) * scale - (rh - H) / 2
        if 0 <= px < W and 0 <= py < H:
            pulse = 0.5 + 0.5 * math.sin(progress * math.pi * 4)
            overlay = frame.copy()
            cv2.circle(overlay, (int(px), int(py)), int(32 + 16 * pulse), _bgr(ACCENT), 2, cv2.LINE_AA)
            cv2.circle(overlay, (int(px), int(py)), 8, _bgr(IVORY), -1, cv2.LINE_AA)
            cv2.line(overlay, (int(px) - 54, int(py)), (int(px) + 54, int(py)), _bgr(GOLD), 1, cv2.LINE_AA)
            cv2.line(overlay, (int(px), int(py) - 54), (int(px), int(py) + 54), _bgr(GOLD), 1, cv2.LINE_AA)
            frame = cv2.addWeighted(overlay, 0.88, frame, 0.12, 0)
    return frame


def _scene_base(scene: Dict[str, Any], primary: np.ndarray | None, secondary: np.ndarray | None,
                progress: float) -> np.ndarray:
    layout = scene.get("layout", "archive")
    info = scene.get("primary") or {}
    seed = int(scene.get("seed", 0))
    moving_still = info.get("media_type") != "video"
    if layout == "archive":
        return _archive_plate(primary, progress, seed, moving_still)
    if layout == "map":
        return _map_base(primary, info, progress)

    canvas = _dark_canvas().copy()
    if layout in {"editorial", "portrait", "document"}:
        if primary is not None:
            # Oversized image plate, crisp grid, and a soft shadow rather than a HUD frame.
            cv2.rectangle(canvas, (64, 174), (1198, 828), (5, 6, 7), -1)
            _paste_cover(canvas, primary, (80, 160, 1100, 650), progress, seed)
            cv2.rectangle(canvas, (80, 160), (1180, 810), (96, 91, 81), 1)
        else:
            cv2.rectangle(canvas, (80, 160), (1180, 810), _bgr((32, 33, 32)), -1)
        if layout == "document":
            # A physical ivory evidence tab, explicitly editorial rather than a fake stamp.
            cv2.rectangle(canvas, (1104, 142), (1180, 184), _bgr(PAPER), -1)
        cv2.line(canvas, (1222, 180), (1222, 812), (68, 65, 57), 1)

    elif layout == "split":
        _paste_cover(canvas, primary, (70, 176, 872, 646), progress, seed)
        _paste_cover(canvas, secondary if secondary is not None else primary,
                     (978, 176, 872, 646), 1.0 - progress, seed + 1)
        cv2.line(canvas, (960, 176), (960, 822), _bgr(ACCENT), 3)
        cv2.rectangle(canvas, (70, 176), (942, 822), (86, 82, 73), 1)
        cv2.rectangle(canvas, (978, 176), (1850, 822), (86, 82, 73), 1)

    elif layout == "data":
        _paste_cover(canvas, primary, (1120, 0, 800, H), progress, seed)
        # Editorial asymmetry: quiet data column on the left, evidence plate on the right.
        fade = np.linspace(0.0, 0.78, 440, dtype=np.float32)[None, :, None]
        roi = canvas[0:H, 1120:1560].astype(np.float32)
        canvas[0:H, 1120:1560] = np.clip(roi * (1.0 - fade) + _dark_canvas()[0:H, 1120:1560] * fade, 0, 255).astype(np.uint8)
        cv2.line(canvas, (70, 190), (70, 880), _bgr(ACCENT), 2)
    return canvas


def _chrome_overlay(scene: Dict[str, Any], ev: Dict[str, Any], script: Dict[str, Any]) -> np.ndarray:
    image = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image, "RGBA")
    mono14, mono15 = _font(FONT_MONO, 14), _font(FONT_MONO, 15)
    draw.rectangle((62, 42, 68, 66), fill=ACCENT + (255,))
    _draw_tracked(draw, (82, 43), "BEHIND THE CURTAIN", mono15, IVORY + (225,), 2)
    chapter = f"NAPOLEON / CHAPTER {_chapter_number(ev):02d} / {ev.get('year', '')}"
    draw.text((W - 64, 47), chapter, font=mono14, fill=IVORY + (170,), anchor="ra")
    draw.text((64, H - 42), _source_label(scene.get("primary") or {}), font=mono14, fill=IVORY + (190,), anchor="la")
    total = max(1, int(ev.get("visual_beat_count", 1)))
    draw.text((W - 64, H - 42), f"VISUAL {int(scene.get('index', 0)) + 1:02d} / {total:02d}", font=mono14, fill=IVORY + (150,), anchor="ra")
    return _to_bgra(image)


def _opening_overlay(ev: Dict[str, Any], script: Dict[str, Any]) -> np.ndarray:
    image = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    # Soft editorial scrim; the archive remains visible on the right.
    scrim = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(scrim, "RGBA")
    for x in range(1180):
        alpha = int(208 * (1.0 - x / 1180.0) ** 1.25)
        sd.line((x, 0, x, H), fill=(5, 7, 8, alpha))
    image.alpha_composite(scrim)
    draw = ImageDraw.Draw(image, "RGBA")
    mono = _font(FONT_MONO, 20)
    _draw_tracked(draw, (100, 538), f"CHAPTER {_chapter_number(ev):02d} / {ev.get('year', '')} / {ev.get('location', '')}", mono, GOLD + (255,), 2)
    draw.line((100, 590, 270, 590), fill=ACCENT + (255,), width=6)
    title = _clean(script.get("chapter_title") or "The archive opens", 90)
    font, lines, size = _fit_text(title.upper(), FONT_DISPLAY, 72, 44, 1040, 3)
    y = 626
    for line in lines:
        draw.text((94, y), line, font=font, fill=IVORY + (255,))
        y += int(size * 1.10)
    return _to_bgra(image)


def _book_overlay(frame: np.ndarray, t_rem: float, show_outro: bool) -> np.ndarray:
    if not show_outro or t_rem > 4.2:
        return frame
    opacity = _smooth((4.2 - t_rem) / 0.55)
    image = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image, "RGBA")
    draw.rectangle((0, 0, W, H), fill=(9, 11, 12, int(225 * opacity)))
    _draw_tracked(draw, (W / 2 - 205, 340), "THE RECORD REMAINS OPEN", _font(FONT_MONO, 19), GOLD + (int(255 * opacity),), 3)
    title = "CONTINUE THROUGH THE ARCHIVE"
    font, _, _ = _fit_text(title, FONT_DISPLAY, 58, 40, 1450, 1)
    draw.text((W / 2, 448), title, font=font, fill=IVORY + (int(255 * opacity),), anchor="mm")
    draw.line((760, 514, 1160, 514), fill=ACCENT + (int(255 * opacity),), width=5)
    draw.text((W / 2, 582), "TWO ILLUSTRATED COLLECTOR'S EDITIONS  /  LINKS IN THE DESCRIPTION",
              font=_font(FONT_GROTESK, 25), fill=MUTED + (int(255 * opacity),), anchor="mm")
    return _alpha_comp_bgra(frame, _to_bgra(image))


def _midroll_overlay() -> np.ndarray:
    image = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image, "RGBA")
    draw.rectangle((W - 640, 104, W - 62, 174), fill=(10, 12, 13, 218), outline=GOLD + (150,), width=1)
    draw.rectangle((W - 640, 104, W - 634, 174), fill=ACCENT + (255,))
    draw.text((W - 612, 119), "THE ILLUSTRATED ARCHIVE  /  COLLECTOR'S EDITIONS", font=_font(FONT_MONO, 15), fill=IVORY + (245,))
    draw.text((W - 612, 145), "Available through the description", font=_font(FONT_GROTESK, 17), fill=MUTED + (245,))
    return _to_bgra(image)


def _finish_frame(frame: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    result = frame.astype(np.float32) * _vignette()
    noise = rng.normal(0, 0.72, (H // 4, W // 4, 1)).astype(np.float32)
    noise = cv2.resize(noise, (W, H), interpolation=cv2.INTER_LINEAR)[:, :, None]
    return np.clip(result + noise, 0, 255).astype(np.uint8)


def _write_qa(qa_frames: Dict[str, np.ndarray], out_path: str) -> None:
    if not qa_frames:
        return
    order = ["archive", "portrait", "document", "editorial", "map", "split", "data"]
    items = [(key, qa_frames[key]) for key in order if key in qa_frames][:6]
    if not items:
        items = list(qa_frames.items())[:6]
    tiles = []
    for label, frame in items:
        tile = cv2.resize(frame, (640, 360), interpolation=cv2.INTER_AREA)
        cv2.rectangle(tile, (0, 0), (220, 38), (10, 12, 13), -1)
        cv2.putText(tile, label.upper(), (16, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.62, _bgr(IVORY), 1, cv2.LINE_AA)
        tiles.append(tile)
    while len(tiles) < 6:
        tiles.append(np.full((360, 640, 3), _bgr(INK), dtype=np.uint8))
    sheet = np.vstack([np.hstack(tiles[:3]), np.hstack(tiles[3:6])])
    cv2.imwrite(out_path, sheet, [cv2.IMWRITE_JPEG_QUALITY, 92])


def render_v41_napoleon_longform_chapter(
    ev: Dict[str, Any], script: Dict[str, Any], voice_dur: float,
    words: Sequence[Dict[str, Any]], audio_m4a: str, out_mp4: str,
    video_clips: Sequence[Any] | None = None, show_outro: bool = False,
    show_midroll_ad: bool = False, qa_out: str | None = None,
    speech_off: float = 2.0, scene_plan: Sequence[Dict[str, Any]] | None = None,
    caption_cues: Sequence[Dict[str, Any]] | None = None,
) -> float:
    outro_len = 4.2 if show_outro else 0.0
    raw = speech_off + float(voice_dur) + (outro_len + 0.35 if show_outro else 1.2)
    total_frames = int(round(raw * FPS))
    total_dur = total_frames / FPS
    if scene_plan is None:
        from v41_napoleon_visual_director import prepare_visual_beats
        scene_plan = prepare_visual_beats(
            ev, script, words, voice_dur, total_dur, speech_off, video_clips,
            os.path.join(os.path.dirname(os.path.abspath(out_mp4)), "visual_beats"), allow_network=False,
        )
    scenes = [dict(scene) for scene in scene_plan]
    if not scenes:
        raise RuntimeError("NAPOLEON Premium requires at least one narration-driven visual beat")
    scenes[-1]["end"] = total_dur
    ev = dict(ev)
    ev["visual_beat_count"] = len(scenes)
    starts = [float(scene["start"]) for scene in scenes]
    captions = CaptionCache(words, speech_off, exact_cues=caption_cues)
    os.makedirs(os.path.dirname(os.path.abspath(out_mp4)), exist_ok=True)
    proc = subprocess.Popen([
        FFMPEG, "-y", "-v", "error",
        "-f", "rawvideo", "-vcodec", "rawvideo", "-pix_fmt", "bgr24",
        "-s", f"{W}x{H}", "-r", str(FPS), "-i", "pipe:0", "-i", audio_m4a,
        "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-profile:v", "high",
        "-level:v", "4.1", "-preset", X264_PRESET, "-crf", X264_CRF, "-pix_fmt", "yuv420p",
        "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
        "-c:a", "copy", "-map_metadata", "-1", "-movflags", "+faststart", "-shortest", out_mp4,
    ], stdin=subprocess.PIPE)

    chapter_key = f"{script.get('chapter_title', '')}|{ev.get('year', 0)}|{_chapter_number(ev)}"
    rng = np.random.default_rng(int.from_bytes(hashlib.sha256(chapter_key.encode()).digest()[:8], "big"))
    cap = None
    primary = secondary = None
    current_scene = -1
    scene_overlay = chrome = opening = midroll = None
    previous_composed = None
    composed = _dark_canvas().copy()
    qa_frames: Dict[str, np.ndarray] = {}
    lower_gradient = np.linspace(0.0, 0.66, 220, dtype=np.float32)[:, None, None]

    try:
        for fi in range(total_frames):
            t = fi / FPS
            si = min(len(scenes) - 1, max(0, int(np.searchsorted(starts, t, side="right")) - 1))
            scene = scenes[si]
            local_t = t - float(scene["start"])
            duration = max(0.1, float(scene["end"]) - float(scene["start"]))
            progress = _clamp01(local_t / duration)
            if si != current_scene:
                previous_composed = composed.copy() if current_scene >= 0 else None
                if cap is not None:
                    cap.release()
                cap, primary, secondary = None, None, None
                info = scene.get("primary") or {}
                if info.get("media_type") == "video" and info.get("path"):
                    cap = cv2.VideoCapture(str(info["path"]))
                elif info.get("path") and os.path.exists(str(info["path"])):
                    primary = cv2.imread(str(info["path"]))
                second_info = scene.get("secondary") or {}
                if second_info.get("path") and os.path.exists(str(second_info["path"])):
                    secondary = cv2.imread(str(second_info["path"]))
                scene_overlay = _scene_overlay(scene, ev, script)
                chrome = _chrome_overlay(scene, ev, script)
                opening = _opening_overlay(ev, script) if si == 0 else None
                midroll = _midroll_overlay() if show_midroll_ad else None
                current_scene = si

            if cap is not None:
                ok, frame_from_video = cap.read()
                if ok and frame_from_video is not None:
                    primary = frame_from_video
                # At the end of a short excerpt, hold its final authentic frame;
                # never restart a visibly looping clip in the same narration beat.
            composed = _scene_base(scene, primary, secondary, progress)
            entrance = _smooth(local_t / 0.72)
            composed = _alpha_comp_bgra(composed, scene_overlay, int(22 * (1 - entrance)), 0, entrance)
            if previous_composed is not None and local_t < 0.55:
                mix = _smooth(local_t / 0.55)
                composed = cv2.addWeighted(composed, mix, previous_composed, 1.0 - mix, 0)

            frame = composed.copy()
            roi = frame[H - 220:H].astype(np.float32)
            frame[H - 220:H] = np.clip(roi * (1.0 - lower_gradient), 0, 255).astype(np.uint8)
            frame = _alpha_comp_bgra(frame, chrome)
            cv2.rectangle(frame, (0, 0), (W, 3), (63, 57, 47), -1)
            cv2.rectangle(frame, (0, 0), (int(W * t / total_dur), 3), _bgr(ACCENT), -1)
            if opening is not None and t < 4.4:
                opacity = _smooth(t / 0.50) * _smooth((4.4 - t) / 0.70)
                frame = _alpha_comp_bgra(frame, opening, int(-18 * (1 - _smooth(t / 0.8))), 0, opacity)
            subtitle, _voice_active = captions.active(t)
            if subtitle is not None and (not show_outro or total_dur - t > outro_len):
                frame = _alpha_comp_bgra(frame, subtitle, 0, H - subtitle.shape[0] - 72)
            if midroll is not None and total_dur * 0.49 <= t <= total_dur * 0.56:
                frame = _alpha_comp_bgra(frame, midroll)
            frame = _book_overlay(frame, total_dur - t, show_outro)
            frame = _finish_frame(frame, rng)
            layout = str(scene.get("layout", "archive"))
            if qa_out and 0.28 <= progress <= 0.36 and layout not in qa_frames:
                qa_frames[layout] = frame.copy()
            proc.stdin.write(frame.tobytes())
    finally:
        if cap is not None:
            cap.release()
        if proc.stdin:
            proc.stdin.close()
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"V41 NAPOLEON PREMIUM FFmpeg failed with rc={rc}")
    if qa_out:
        _write_qa(qa_frames, qa_out)
    print(f"[V41 NAPOLEON PREMIUM OK] {out_mp4} ({total_dur:.1f}s, {len(scenes)} narration-led beats)", flush=True)
    return total_dur


def _contain_plate(image: np.ndarray | None, width: int, height: int) -> np.ndarray:
    plate = np.full((height, width, 3), _bgr((19, 20, 20)), dtype=np.uint8)
    if image is None or image.size == 0:
        return plate
    ih, iw = image.shape[:2]
    scale = min(width / iw, height / ih)
    resized = cv2.resize(image, (max(1, int(iw * scale)), max(1, int(ih * scale))), interpolation=cv2.INTER_AREA)
    x, y = (width - resized.shape[1]) // 2, (height - resized.shape[0]) // 2
    plate[y:y + resized.shape[0], x:x + resized.shape[1]] = resized
    return plate


def render_v41_napoleon_book_interstitial(
    book1_path: str, book2_path: str, audio_mp3: str, voice_dur: float, out_mp4: str,
) -> float:
    """A short, visually consistent collector's-edition interlude, not a legacy ad template."""
    total_dur = int(round(max(8.5, float(voice_dur) + 1.2) * FPS)) / FPS
    total_frames = int(round(total_dur * FPS))
    book1 = cv2.imread(book1_path) if book1_path and os.path.exists(book1_path) else None
    book2 = cv2.imread(book2_path) if book2_path and os.path.exists(book2_path) else None
    books = _dark_canvas().copy()
    cv2.rectangle(books, (1070, 212), (1390, 900), (5, 6, 7), -1)
    cv2.rectangle(books, (1390, 172), (1750, 900), (5, 6, 7), -1)
    books[190:870, 1080:1390] = _contain_plate(book1, 310, 680)
    books[150:870, 1410:1750] = _contain_plate(book2, 340, 720)
    cv2.line(books, (1010, 150), (1010, 900), _bgr(ACCENT), 2)

    overlay_image = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay_image, "RGBA")
    _draw_tracked(draw, (96, 196), "THE ILLUSTRATED ARCHIVE / COLLECTOR'S EDITION", _font(FONT_MONO, 17), GOLD + (255,), 2)
    font, lines, size = _fit_text("FIFTY STORIES. TWO VOLUMES.", FONT_DISPLAY, 72, 48, 830, 4)
    y = 282
    for line in lines:
        draw.text((88, y), line, font=font, fill=IVORY + (255,))
        y += int(size * 1.10)
    draw.line((96, y + 24, 264, y + 24), fill=ACCENT + (255,), width=6)
    draw.text((96, y + 72), "172 FULL-COLOR PAGES", font=_font(FONT_BOLD, 31), fill=PAPER + (255,))
    draw.text((96, y + 128), "THE DECLASSIFIED VAULT  /  HISTORY UNSEALED", font=_font(FONT_GROTESK, 23), fill=MUTED + (255,))
    draw.text((96, 880), "AVAILABLE THROUGH THE LINKS IN THE DESCRIPTION", font=_font(FONT_MONO, 17), fill=IVORY + (220,))
    overlay = _to_bgra(overlay_image)
    os.makedirs(os.path.dirname(os.path.abspath(out_mp4)), exist_ok=True)
    proc = subprocess.Popen([
        FFMPEG, "-y", "-v", "error", "-f", "rawvideo", "-vcodec", "rawvideo",
        "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "pipe:0",
        "-i", audio_mp3, "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264",
        "-preset", X264_PRESET, "-crf", X264_CRF, "-pix_fmt", "yuv420p", "-c:a", "aac",
        "-b:a", "256k", "-af", f"loudnorm=I=-14:TP=-1.5:LRA=9,apad=whole_dur={total_dur:.4f},atrim=0:{total_dur:.4f}",
        "-movflags", "+faststart", "-shortest", out_mp4,
    ], stdin=subprocess.PIPE)
    rng = np.random.default_rng(50172)
    try:
        for fi in range(total_frames):
            t = fi / FPS
            entrance = _smooth(t / 0.8)
            frame = books.copy()
            frame = _alpha_comp_bgra(frame, overlay, int(20 * (1 - entrance)), 0, entrance)
            fade = _smooth(t / 0.25) * _smooth((total_dur - t) / 0.45)
            if fade < 0.999:
                frame = np.clip(frame.astype(np.float32) * fade, 0, 255).astype(np.uint8)
            proc.stdin.write(_finish_frame(frame, rng).tobytes())
    finally:
        if proc.stdin:
            proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("NAPOLEON Premium book interstitial encoding failed")
    return total_dur


def generate_v41_napoleon_premium_thumbnail(
    hero_img_path: str, second_img_path: str | None, brand: str,
    headline_white: str, headline_red: str, stamp_badge: str, out_jpg: str,
    center_pill: str | None = None, teaser: str | None = None,
) -> str:
    """Real-archive editorial cover; never calls the legacy AI key-art generator."""
    tw, th = 1280, 720
    hero = cv2.imread(hero_img_path) if hero_img_path and os.path.exists(hero_img_path) else None
    canvas = np.full((th, tw, 3), _bgr(INK), dtype=np.uint8)
    if hero is not None:
        background = _cover_crop(hero, tw, th)
        background = cv2.GaussianBlur(background, (0, 0), 18)
        canvas = np.clip(background.astype(np.float32) * 0.24, 0, 255).astype(np.uint8)
        plate = _cover_crop(hero, 686, th, zoom=1.02, pan_x=0.04)
        canvas[:, 594:1280] = _grade_archive(plate)
    # Left reading field and clean vertical rule.
    gradient = np.linspace(0.97, 0.10, 640, dtype=np.float32)[None, :, None]
    roi = canvas[:, :640].astype(np.float32)
    canvas[:, :640] = np.clip(roi * (1.0 - gradient) + np.array(_bgr(INK))[None, None, :] * gradient, 0, 255).astype(np.uint8)
    cv2.rectangle(canvas, (586, 0), (590, th), _bgr(ACCENT), -1)

    image = Image.fromarray(cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB)).convert("RGBA")
    draw = ImageDraw.Draw(image, "RGBA")
    mono = _font(FONT_MONO, 17)
    _draw_tracked(draw, (58, 50), f"{_clean(brand, 28)} / {center_pill or stamp_badge or 'ARCHIVE'}", mono, GOLD + (255,), 2)
    draw.line((58, 91, 184, 91), fill=ACCENT + (255,), width=5)

    white = _clean(headline_white or "THE UNTOLD RECORD", 30).upper()
    accent = _clean(headline_red or "ARCHIVE", 22).upper()
    font, lines, size = _fit_text(white, FONT_DISPLAY, 82, 48, 500, 3)
    y = 156
    for line in lines:
        draw.text((52, y), line, font=font, fill=IVORY + (255,))
        y += int(size * 1.04)
    font2, lines2, size2 = _fit_text(accent, FONT_DISPLAY, 82, 44, 500, 2)
    y += 8
    for line in lines2:
        draw.text((52, y), line, font=font2, fill=ACCENT + (255,))
        y += int(size2 * 1.04)

    label = _clean(teaser or "THE COMPLETE ARCHIVAL RECORD", 44).upper()
    font3, lines3, _ = _fit_text(label, FONT_MONO, 18, 14, 488, 2)
    y = min(602, max(548, y + 34))
    for line in lines3:
        draw.text((58, y), line, font=font3, fill=PAPER + (240,))
        y += 28
    draw.text((58, 672), "AUTHENTIC SOURCES  /  EDITORIAL DOCUMENTARY", font=_font(FONT_MONO, 13), fill=MUTED + (235,))
    # No typography in YouTube's bottom-right duration-badge zone.
    os.makedirs(os.path.dirname(os.path.abspath(out_jpg)), exist_ok=True)
    image.convert("RGB").save(out_jpg, "JPEG", quality=94, optimize=True, progressive=True, dpi=(500, 500))
    print(f"[NAPOLEON PREMIUM THUMBNAIL] {out_jpg} (real archive / editorial cover)", flush=True)
    return out_jpg

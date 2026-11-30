"""V41 NAPOLEON archive-first 16:9 long-form chapter renderer.

Approved language:
  * authentic archive owns the screen;
  * English narration and readable captions drive the edit;
  * no expert, talking head, or picture-in-picture cabin;
  * tiny voice activity mark only;
  * white type with restrained amber emphasis;
  * reconstruction is always disclosed.
"""
from __future__ import annotations

import hashlib
import math
import os
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, Iterable, List, Sequence, Tuple

import cv2
import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageFont

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
W, H, FPS = 1920, 1080, 24
AMBER = (58, 191, 246)  # BGR
IVORY = (250, 249, 248)
FONT_BLACK = os.path.join(os.path.dirname(__file__), "fonts", "Montserrat-Black.ttf")
FONT_BOLD = os.path.join(os.path.dirname(__file__), "fonts", "Montserrat-Bold.ttf")
FONT_MONO = os.path.join(os.path.dirname(__file__), "fonts", "JetBrainsMono-Bold.ttf")


def _font(path: str, size: int) -> ImageFont.FreeTypeFont:
    if not os.path.exists(path):
        path = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    return ImageFont.truetype(path, size)


def _word_fields(word: Dict[str, Any], speech_off: float) -> Tuple[str, float, float]:
    text = str(word.get("w", word.get("word", ""))).strip()
    start = float(word.get("s", word.get("t0", word.get("start", 0.0)))) + speech_off
    end = float(word.get("e", word.get("t1", word.get("end", start + 0.24)))) + speech_off
    return text, start, max(start + 0.04, end)


def _caption_cues(words: Sequence[Dict[str, Any]], speech_off: float = 0.45) -> List[Dict[str, Any]]:
    cues: List[Dict[str, Any]] = []
    buf: List[Dict[str, Any]] = []
    for raw in words or []:
        text, start, end = _word_fields(raw, speech_off)
        if not text:
            continue
        buf.append({"text": text, "start": start, "end": end})
        hard_stop = bool(re.search(r"[.!?]$", text))
        soft_stop = bool(re.search(r"[,;:]$", text)) and len(buf) >= 5
        if len(buf) >= 8 or hard_stop or soft_stop:
            cues.append({"start": buf[0]["start"], "end": buf[-1]["end"] + 0.10, "words": buf})
            buf = []
    if buf:
        cues.append({"start": buf[0]["start"], "end": buf[-1]["end"] + 0.10, "words": buf})
    for i in range(len(cues) - 1):
        cues[i]["end"] = min(cues[i]["end"], cues[i + 1]["start"] - 0.01)
    return cues


def _split_two_lines(tokens: Sequence[str]) -> List[List[str]]:
    if len(tokens) <= 5:
        return [list(tokens)]
    widths = [len(x) for x in tokens]
    total = sum(widths) + len(tokens) - 1
    running = 0
    cut = max(2, len(tokens) // 2)
    best = 10**9
    for i in range(2, len(tokens) - 1):
        running = sum(widths[:i]) + i - 1
        diff = abs(total - 2 * running)
        if diff < best:
            cut, best = i, diff
    return [list(tokens[:cut]), list(tokens[cut:])]


class CaptionCache:
    def __init__(self, words: Sequence[Dict[str, Any]], speech_off: float = 0.45):
        self.cues = _caption_cues(words, speech_off)
        self.cache: Dict[Tuple[int, int], np.ndarray] = {}

    def active(self, t: float) -> Tuple[np.ndarray | None, bool]:
        ci = -1
        for i, cue in enumerate(self.cues):
            if cue["start"] <= t <= cue["end"]:
                ci = i
                break
        if ci < 0:
            return None, False
        cue = self.cues[ci]
        ai = 0
        for j, word in enumerate(cue["words"]):
            if t >= word["start"] - 0.025:
                ai = j
        key = (ci, ai)
        if key in self.cache:
            return self.cache[key], True

        tokens = [w["text"].upper() for w in cue["words"]]
        lines = _split_two_lines(tokens)
        max_w = 1550
        size = 52
        while size >= 34:
            f = _font(FONT_BLACK, size)
            dummy = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
            if max(dummy.textlength(" ".join(line), font=f) for line in lines) <= max_w:
                break
            size -= 2
        f = _font(FONT_BLACK, size)
        line_h = int(size * 1.24)
        im = Image.new("RGBA", (W, line_h * len(lines) + 30), (0, 0, 0, 0))
        d = ImageDraw.Draw(im, "RGBA")
        token_index = 0
        y = 8
        for line in lines:
            widths = [d.textlength(tok, font=f) for tok in line]
            gap = d.textlength(" ", font=f)
            total = sum(widths) + gap * max(0, len(line) - 1)
            x = (W - total) / 2
            for tok, tw in zip(line, widths):
                active = token_index == ai
                fill = (246, 191, 58, 255) if active else (248, 249, 250, 255)
                d.text((x, y + 4), tok, font=f, fill=(0, 0, 0, 185), stroke_width=8, stroke_fill=(0, 0, 0, 185))
                d.text((x, y), tok, font=f, fill=fill, stroke_width=3, stroke_fill=(3, 6, 9, 240))
                x += tw + gap
                token_index += 1
            y += line_h
        arr = cv2.cvtColor(np.asarray(im), cv2.COLOR_RGBA2BGRA)
        self.cache[key] = arr
        return arr, True


def _alpha_comp_bgra(frame: np.ndarray, overlay: np.ndarray, x: int, y: int) -> np.ndarray:
    h, w = overlay.shape[:2]
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(frame.shape[1], x + w), min(frame.shape[0], y + h)
    if x1 <= x0 or y1 <= y0:
        return frame
    ov = overlay[y0 - y:y1 - y, x0 - x:x1 - x]
    a = ov[:, :, 3:4].astype(np.float32) / 255.0
    frame[y0:y1, x0:x1] = np.clip(ov[:, :, :3] * a + frame[y0:y1, x0:x1] * (1 - a), 0, 255).astype(np.uint8)
    return frame


def _fit_archive(frame: np.ndarray) -> np.ndarray:
    """Preserve archive geometry; a dark blurred duplicate fills unused widescreen space."""
    if frame is None or frame.size == 0:
        return np.full((H, W, 3), (7, 8, 10), dtype=np.uint8)
    ih, iw = frame.shape[:2]
    cover = max(W / iw, H / ih)
    bg = cv2.resize(frame, (max(W, int(iw * cover)), max(H, int(ih * cover))), interpolation=cv2.INTER_AREA)
    x0, y0 = (bg.shape[1] - W) // 2, (bg.shape[0] - H) // 2
    bg = bg[y0:y0 + H, x0:x0 + W]
    bg = cv2.GaussianBlur(bg, (0, 0), 24)
    bg = np.clip(bg.astype(np.float32) * 0.34, 0, 255).astype(np.uint8)
    contain = min(W / iw, H / ih)
    fg = cv2.resize(frame, (max(1, int(iw * contain)), max(1, int(ih * contain))), interpolation=cv2.INTER_AREA)
    x, y = (W - fg.shape[1]) // 2, (H - fg.shape[0]) // 2
    bg[y:y + fg.shape[0], x:x + fg.shape[1]] = fg
    return bg


def _clip_info(item: Any) -> Dict[str, Any]:
    if isinstance(item, dict):
        return dict(item)
    return {"path": str(item), "source": "archive", "is_archival": True, "exact_story": True}


def _source_label(info: Dict[str, Any]) -> str:
    if info.get("reconstruction") or "reconstruction" in str(info.get("source", "")).lower():
        return "DRAMATIC RECONSTRUCTION  •  SOURCE-BASED"
    source = str(info.get("source", "ARCHIVE")).replace("_", " ").upper()
    if info.get("is_archival"):
        return f"AUTHENTIC ARCHIVE  •  {source}"[:70]
    if info.get("exact_story"):
        return f"VERIFIED EVENT FOOTAGE  •  {source}"[:70]
    return f"CONTEXT FOOTAGE  •  {source}"[:70]


def _draw_identity(frame: np.ndarray, label: str, title: str, t: float, progress: float,
                   voice_active: bool, reconstruction: bool = False) -> np.ndarray:
    im = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)).convert("RGBA")
    d = ImageDraw.Draw(im, "RGBA")
    mono = _font(FONT_MONO, 17)
    small = _font(FONT_MONO, 14)
    accent = (239, 68, 68, 255) if reconstruction else (246, 191, 58, 255)
    box_w = min(690, 42 + int(d.textlength(label, font=mono)))
    d.rounded_rectangle((42, 32, 42 + box_w, 78), radius=4, fill=(3, 7, 11, 192), outline=(255, 255, 255, 34), width=1)
    d.rectangle((42, 32, 48, 78), fill=accent)
    d.text((63, 46), label, font=mono, fill=(238, 243, 247, 242))
    d.text((W - 44, 49), "BEHIND THE CURTAIN  •  V41 SOURCE LEDGER", font=small, fill=(225, 231, 238, 145), anchor="ra")
    # Evidence progress is only two pixels tall.
    d.rectangle((42, 92, W - 42, 94), fill=(255, 255, 255, 36))
    d.rectangle((42, 92, 42 + int((W - 84) * max(0, min(1, progress))), 94), fill=accent)
    if voice_active:
        # Tiny voice motion: 5.5% of frame width maximum, never a presenter cabin.
        x0, y0 = 48, H - 42
        d.ellipse((x0, y0 - 3, x0 + 8, y0 + 5), fill=accent)
        for i in range(11):
            amp = 2 + int(6 * abs(math.sin(t * 7.1 + i * 0.82)) * abs(math.sin(t * 2.3)))
            x = x0 + 20 + i * 7
            d.line((x, y0 - amp, x, y0 + amp), fill=(230, 236, 242, 155), width=2)
    return cv2.cvtColor(np.asarray(im.convert("RGB")), cv2.COLOR_RGB2BGR)


def _opening_title(frame: np.ndarray, chapter: str, t: float) -> np.ndarray:
    if t > 1.8:
        return frame
    a = min(1.0, t / 0.38, (1.8 - t) / 0.38)
    im = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)).convert("RGBA")
    d = ImageDraw.Draw(im, "RGBA")
    d.rectangle((0, H - 330, W, H), fill=(2, 5, 8, int(135 * a)))
    f1, f2 = _font(FONT_BLACK, 64), _font(FONT_MONO, 20)
    text = re.sub(r"\s+", " ", chapter.strip()).upper()[:58]
    d.text((72, H - 235), text, font=f1, fill=(248, 249, 250, int(255 * a)), stroke_width=3, stroke_fill=(0, 0, 0, int(170 * a)))
    d.text((75, H - 142), "V41  •  NAPOLEON 16:9 ARCHIVE", font=f2, fill=(246, 191, 58, int(255 * a)))
    return cv2.cvtColor(np.asarray(im.convert("RGB")), cv2.COLOR_RGB2BGR)


def _book_overlay(frame: np.ndarray, t_rem: float, show_outro: bool) -> np.ndarray:
    if not show_outro or t_rem > 4.2:
        return frame
    p = max(0.0, min(1.0, (4.2 - t_rem) / 0.5))
    frame = np.clip(frame.astype(np.float32) * (1 - 0.72 * p), 0, 255).astype(np.uint8)
    im = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)).convert("RGBA")
    d = ImageDraw.Draw(im, "RGBA")
    f1, f2, f3 = _font(FONT_BLACK, 58), _font(FONT_BOLD, 29), _font(FONT_MONO, 20)
    d.text((W // 2, 365), "CONTINUE THE ARCHIVE", font=f1, fill=(248, 249, 250, int(255 * p)), anchor="mm")
    d.text((W // 2, 455), "THE DECLASSIFIED VAULT  •  HISTORY UNSEALED", font=f2, fill=(246, 191, 58, int(255 * p)), anchor="mm")
    d.line((520, 515, 1400, 515), fill=(246, 191, 58, int(235 * p)), width=4)
    d.text((W // 2, 570), "AVAILABLE ON AMAZON", font=f3, fill=(235, 240, 245, int(250 * p)), anchor="mm")
    return cv2.cvtColor(np.asarray(im.convert("RGB")), cv2.COLOR_RGB2BGR)


def render_v41_napoleon_longform_chapter(ev: Dict[str, Any], script: Dict[str, Any], voice_dur: float,
                             words: Sequence[Dict[str, Any]], audio_m4a: str, out_mp4: str,
                             video_clips: Sequence[Any] | None = None, show_outro: bool = False,
                             show_midroll_ad: bool = False, qa_out: str | None = None,
                             speech_off: float = 2.0) -> float:
    outro_len = 4.2 if show_outro else 0.0
    raw = speech_off + float(voice_dur) + (outro_len + 0.35 if show_outro else 1.2)
    total_frames = int(round(raw * FPS))
    total_dur = total_frames / FPS
    clips = [_clip_info(x) for x in (video_clips or []) if _clip_info(x).get("path")]
    photos = [str(x) for x in (ev.get("images") or []) if x]
    chapter = str(script.get("chapter_title") or ev.get("display_date") or "THE ARCHIVE OPENS")
    seed_bytes = hashlib.sha256(f"{chapter}|{ev.get('year', 0)}".encode("utf-8")).digest()
    rng = np.random.default_rng(int.from_bytes(seed_bytes[:8], "big"))
    # Variable scene rhythm prevents template repetition; each architecture receives a distinct cadence.
    scene_bounds = [0.0]
    while scene_bounds[-1] < total_dur:
        scene_bounds.append(min(total_dur, scene_bounds[-1] + float(rng.uniform(5.2, 9.3))))
    scene_sources: List[Tuple[str, Dict[str, Any]]] = []
    offset = int(seed_bytes[8]) % max(1, len(clips))
    for i in range(len(scene_bounds) - 1):
        if clips:
            info = clips[(offset + i * 3) % len(clips)]
            scene_sources.append(("video", info))
        elif photos:
            scene_sources.append(("photo", {"path": photos[(offset + i) % len(photos)], "source": "verified archival photograph", "is_archival": True}))
        else:
            scene_sources.append(("blank", {"source": "source ledger unavailable"}))

    captions = CaptionCache(words, speech_off)
    os.makedirs(os.path.dirname(os.path.abspath(out_mp4)), exist_ok=True)
    proc = subprocess.Popen([
        FFMPEG, "-y", "-v", "error",
        "-f", "rawvideo", "-vcodec", "rawvideo", "-pix_fmt", "bgr24",
        "-s", f"{W}x{H}", "-r", str(FPS), "-i", "pipe:0", "-i", audio_m4a,
        "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-profile:v", "high",
        "-level:v", "4.1", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "copy", "-map_metadata", "-1", "-movflags", "+faststart", "-shortest", out_mp4,
    ], stdin=subprocess.PIPE)

    current_scene = -1
    cap = None
    photo = None
    last = np.full((H, W, 3), (7, 8, 10), dtype=np.uint8)
    qa_frames: List[np.ndarray] = []
    gradient = np.linspace(0, 0.62, 220, dtype=np.float32)[:, None, None]
    try:
        for fi in range(total_frames):
            t = fi / FPS
            si = min(len(scene_sources) - 1, max(0, np.searchsorted(scene_bounds, t, side="right") - 1))
            kind, info = scene_sources[si]
            if si != current_scene:
                if cap is not None:
                    cap.release()
                cap, photo = None, None
                if kind == "video":
                    cap = cv2.VideoCapture(str(info["path"]))
                elif kind == "photo":
                    photo = cv2.imread(str(info["path"]))
                current_scene = si
            if kind == "video" and cap is not None:
                ok, fr = cap.read()
                if not ok:
                    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    ok, fr = cap.read()
                if ok:
                    last = fr
            elif kind == "photo" and photo is not None:
                # Verified still fallback: restrained restoration drift, never fake moving footage.
                z = 1.0 + 0.025 * ((t - scene_bounds[si]) / max(0.1, scene_bounds[si + 1] - scene_bounds[si]))
                base = _fit_archive(photo)
                nw, nh = int(W * z), int(H * z)
                zz = cv2.resize(base, (nw, nh), interpolation=cv2.INTER_CUBIC)
                last = zz[(nh - H)//2:(nh - H)//2 + H, (nw - W)//2:(nw - W)//2 + W]
            else:
                last = np.full((H, W, 3), (7, 8, 10), dtype=np.uint8)

            frame = _fit_archive(last)
            frame = np.clip((frame.astype(np.float32) - 5) * 1.055, 0, 255).astype(np.uint8)
            # Lower readability gradient, no heavy caption box.
            roi = frame[H - 220:H].astype(np.float32)
            frame[H - 220:H] = np.clip(roi * (1 - gradient), 0, 255).astype(np.uint8)
            sub, voice_active = captions.active(t)
            reconstruction = bool(info.get("reconstruction") or "reconstruction" in str(info.get("source", "")).lower())
            frame = _draw_identity(frame, _source_label(info), chapter, t, t / max(0.1, total_dur), voice_active, reconstruction)
            frame = _opening_title(frame, chapter, t)
            if sub is not None and (not show_outro or total_dur - t > outro_len):
                frame = _alpha_comp_bgra(frame, sub, 0, H - sub.shape[0] - 56)
            if show_midroll_ad and total_dur * 0.49 <= t <= total_dur * 0.56:
                im = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)).convert("RGBA")
                d = ImageDraw.Draw(im, "RGBA"); f = _font(FONT_MONO, 17)
                d.rounded_rectangle((W - 560, 118, W - 42, 186), radius=5, fill=(3, 7, 11, 195), outline=(246, 191, 58, 155), width=2)
                d.text((W - 535, 140), "THE OFFICIAL HISTORY BOOKS  •  AMAZON", font=f, fill=(242, 244, 247, 245))
                frame = cv2.cvtColor(np.asarray(im.convert("RGB")), cv2.COLOR_RGB2BGR)
            frame = _book_overlay(frame, total_dur - t, show_outro)
            # Fine restoration grain and a single-frame organic cut flash.
            noise = rng.normal(0, 1.15, (H, W, 1))
            frame = np.clip(frame.astype(np.float32) + noise, 0, 255).astype(np.uint8)
            if si > 0 and abs(t - scene_bounds[si]) < 0.06:
                frame = np.clip(frame.astype(np.float32) + 24, 0, 255).astype(np.uint8)
            if qa_out and fi in {int(total_frames*x) for x in (0.05, 0.25, 0.5, 0.75, 0.94)}:
                qa_frames.append(frame.copy())
            proc.stdin.write(frame.tobytes())
    finally:
        if cap is not None:
            cap.release()
        if proc.stdin:
            proc.stdin.close()
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"V41 NAPOLEON 16:9 FFmpeg failed with rc={rc}")
    if qa_out and qa_frames:
        thumbs = [cv2.resize(x, (480, 270)) for x in qa_frames]
        cv2.imwrite(qa_out, np.hstack(thumbs))
    print(f"[V41 NAPOLEON 16:9 RENDER OK] {out_mp4} ({total_dur:.1f}s, archive-first, no expert/PIP)", flush=True)
    return total_dur

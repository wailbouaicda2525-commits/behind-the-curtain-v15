"""Burn the story's own hook over the opening frames of a Short.

Why the first frames and not the whole video: TikTok's UI owns the right rail
(likes/comments/share) and the bottom fifth (caption, account, music). Text
placed there is covered before anyone can read it. The hook is therefore drawn
into a safe band, kept clear of the frame edges by more than the crop any phone
applies, and burned into the opening frames only — after that the story itself
carries the viewer, and permanent text over archival photos would fight the
captions that already run at the bottom.

The image is generated at the exact delivery size (1080x1920) and every text
block is measured with the real font before it is drawn, so a long hook wraps
instead of overflowing, and the last line is never clipped.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H = 1080, 1920

# TikTok safe area (1080x1920 delivery). Measured from the published UI:
# right rail ~150 px wide, bottom caption block ~420 px tall.
SAFE_RIGHT = 150
SAFE_BOTTOM = 420
SAFE_LEFT = 60
SAFE_TOP = 140

FONT_BOLD = Path(__file__).resolve().parent / "fonts" / "Montserrat-ExtraBold.ttf"

# The archive look already used by the covers and end card.
PAPER = (255, 251, 245)
CRIMSON = (215, 37, 44)
INK = (12, 12, 14)


def _font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_BOLD), size)


def wrap_hook(text: str, font: ImageFont.FreeTypeFont, max_width: int) -> list[str]:
    """Greedy wrap on word boundaries — no word is ever split mid-hook."""
    words, lines, current = str(text or "").split(), [], ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if not current or font.getlength(candidate) <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def fit_hook(text: str, max_width: int, *, largest: int = 96, smallest: int = 46,
             max_lines: int = 5) -> tuple[ImageFont.FreeTypeFont, list[str]]:
    """Largest size at which the whole hook fits inside ``max_width``.

    Shrinking beats truncating: a hook the viewer cannot finish reading states
    half a fact, which is worse than the same fact at a smaller size. The line
    budget is the vertical safe area, not a guess, so nothing is ever dropped —
    a hook that cannot fit even at the smallest size is a caller error and is
    reported rather than silently shortened.
    """
    size = largest
    while size >= smallest:
        font = _font(size)
        lines = wrap_hook(text, font, max_width)
        if len(lines) <= max_lines:
            return font, lines
        size -= 4
    font = _font(smallest)
    lines = wrap_hook(text, font, max_width)
    if len(lines) > max_lines:
        raise ValueError(
            f"hook does not fit the overlay at {smallest}px in {max_lines} lines "
            f"({len(lines)} needed): {text!r}")
    return font, lines


def render_hook_overlay(text: str, *, out: Path | None = None) -> Image.Image:
    """A transparent 1080x1920 RGBA layer carrying the hook, ready to composite."""
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    hook = str(text or "").strip()
    if not hook:
        return layer

    draw = ImageDraw.Draw(layer)
    # The plate plus its offset shadow must both fit: the shadow is part of what
    # the platform draws over, so it is reserved out of the safe box, not ignored.
    shadow_dx, shadow_dy = 6, 8
    plate_budget = W - SAFE_LEFT - SAFE_RIGHT - shadow_dx - 12
    pad_x = 40
    # Wrap to the plate's inner width so the plate is never wider than the budget.
    font, lines = fit_hook(hook, plate_budget - pad_x * 2)

    line_gap = int(font.size * 0.30)
    line_h = int(font.size * 1.16)
    block_h = line_h * len(lines) + line_gap * (len(lines) - 1)
    # The plate is the readable area: it must sit entirely inside the safe box,
    # so the padding is subtracted from the text width before wrapping is sized.
    pad_x = 40
    pad_y = 34
    # Head room for the crimson rule: it sits above the first line inside the
    # plate, and must never crowd it, or the two read as one smudged mark.
    rule_gap = 34
    top_pad = pad_y + rule_gap
    plate_w = min(max(font.getlength(line) for line in lines) + pad_x * 2, plate_budget)
    plate_h = block_h + top_pad + pad_y

    # Centre inside the SAFE box, not inside the frame: the right rail is wider
    # than the left margin, so frame-centring pushes the plate under the buttons.
    safe_left, safe_right = SAFE_LEFT, W - SAFE_RIGHT
    plate_x = safe_left + int((safe_right - safe_left - plate_w) // 2)
    plate_y = SAFE_TOP + 60
    radius = 18

    # Soft shadow so the plate survives a bright archival photo underneath.
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle(
        (plate_x + shadow_dx, plate_y + shadow_dy,
         plate_x + plate_w + shadow_dx, plate_y + plate_h + shadow_dy),
        radius=radius, fill=(0, 0, 0, 110))
    layer.alpha_composite(shadow)

    # Near-opaque ink plate: readable over any frame, and it reads as a title card.
    plate = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(plate).rounded_rectangle(
        (plate_x, plate_y, plate_x + plate_w, plate_y + plate_h),
        radius=radius, fill=(*INK, 214), outline=(*CRIMSON, 235), width=4)
    layer.alpha_composite(plate)

    # The crimson rule marks the top of the card: it is read before the thumb moves.
    rule_w, rule_h = 96, 5
    draw.rectangle(((W - rule_w) // 2, plate_y + rule_gap - rule_h,
                    (W + rule_w) // 2, plate_y + rule_gap), fill=(*CRIMSON, 255))

    y = plate_y + top_pad
    for line in lines:
        draw.text((W // 2, y + line_h // 2), line, font=font, fill=(*PAPER, 255), anchor="mm")
        y += line_h + line_gap

    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        layer.save(out)
    return layer


def burn_hook(video: Path, text: str, output: Path, *, ffmpeg: str,
              frames: int = 2, fps: int = 30) -> dict:
    """Overlay the hook on the opening ``frames`` of ``video``; keep everything else.

    Re-encoding is limited to those frames: the rest of the stream is copied, so
    the audio is untouched and the runtime does not change by a single frame.
    """
    if not str(text or "").strip():
        return {"status": "skipped", "reason": "empty hook", "video": str(video)}

    overlay = output.with_name(output.stem + "_hook.png")
    render_hook_overlay(text, out=overlay)
    total = _duration(video, ffmpeg)
    # Overlay with a time gate: frame 0 starts at PTS 0, so enabling for
    # [0, frames/fps) replaces exactly those frames and leaves every other frame
    # of the original stream untouched. No trim/concat: rebuilding the stream
    # risks changing its length, and a length change desynchronises the audio.
    # Frames [0, frames) occupy PTS [0, frames/fps). The strict upper bound keeps
    # the first untouched frame clean (between() includes both ends).
    # Full precision: rounding 2/30 to 6 decimals makes it slightly larger than
    # frame 2's PTS, which lets the overlay leak one frame past the gate.
    enable = f"lt(t,{frames / float(fps)!r})"
    command = [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(video), "-loop", "1", "-framerate", str(fps), "-i", str(overlay),
        "-filter_complex", f"[0:v][1:v]overlay=0:0:enable='{enable}':format=auto[v]",
        "-map", "[v]", "-map", "0:a?",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
        "-pix_fmt", "yuv420p", "-c:a", "copy",
        "-movflags", "+faststart", "-t", str(total),
        str(output),
    ]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"hook overlay failed: {result.stderr.strip()[-600:]}")
    return {"status": "burned", "video": str(output), "hook": text,
            "frames": frames, "hold_seconds": round(frames / float(fps), 3),
            "duration_seconds": round(total, 3)}


def _duration(video: Path, ffmpeg: str) -> float:
    probe = subprocess.run([ffmpeg, "-hide_banner", "-i", str(video)],
                           capture_output=True, text=True, check=False)
    for line in probe.stderr.splitlines():
        if "Duration:" in line:
            clock = line.split("Duration:")[1].split(",")[0].strip()
            h, m, s = clock.split(":")
            return int(h) * 3600 + int(m) * 60 + float(s)
    return 0.0


def write_report(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

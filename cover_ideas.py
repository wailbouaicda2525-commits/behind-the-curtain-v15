#!/usr/bin/env python3
"""Generative "new idea" covers for BEHIND THE CURTAIN — one NEW composition per NEW video.

Owner (2026-12-01, in darija/Arabic): the miniature must never be one fixed template and
must not rotate through a fixed set of templates either.  Every poster is *generated*
from continuous values — structure, name position, alignment, coloured rule, colour,
zoom, frame, letter size, ornaments — while keeping the reference identity ("Sunny Day"
look of the Berlin Blockade cover): paper, a REAL archival image treated in RED, a thin
hairline frame and the big Cinzel story name.  No AI visuals, no text except the name.

Everything here is deterministic: the same seed (story id + real photo) always yields the
same poster, so a re-run reproduces it; the generator also refuses a composition too close
to the last few published ideas, so consecutive covers never look alike.

Geometry rules (hard, re-rolled until satisfied):
  * name block and photo both inside TikTok's 3:4 grid-safe band (y 240..1680, x 0..1080)
  * photo at least 640x520 px, name at most 3 balanced lines, name never overlaps the photo
  * canvas 1080x1920, paper background, exactly one outer hairline frame
"""
from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass, asdict, fields
from pathlib import Path
from typing import Any, Iterable, Sequence

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps

from tiktok_oneframe_cover import (
    CANVAS_W, CANVAS_H, CRIMSON, CRIMSON_DEEP, GRID_SAFE_BOTTOM, GRID_SAFE_TOP, HAIRLINE, INK, PAPER,
    TITLE_MAX_LINES, _load_font, _measure, _paper, break_balanced_lines,
)

ROOT = Path(__file__).resolve().parent
TITLE_FONT = ROOT / "fonts" / "Cinzel-Var.ttf"

# --- Red ramp: the colour dimension is a continuous position on a three-stop red ramp -------
REDS = ((128, 22, 30), (92, 12, 20), (176, 34, 38))       # crimson -> oxblood -> scarlet
PHOTO_MIN_W, PHOTO_MIN_H = 640, 520
SAFE_H = GRID_SAFE_BOTTOM - GRID_SAFE_TOP                   # 1440


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _mix(c0: tuple[int, int, int], c1: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return tuple(int(round(_lerp(c0[i], c1[i], t))) for i in range(3))  # type: ignore[return-value]


def red_color(position: float, darken: float = 0.0) -> tuple[int, int, int]:
    """Continuous red: 0 = crimson, 0.5 = oxblood, 1 = scarlet; ``darken`` pulls it toward the deep shadow."""
    p = min(max(float(position), 0.0), 1.0)
    if p < 0.5:
        color = _mix(REDS[0], REDS[1], p * 2)
    else:
        color = _mix(REDS[1], REDS[2], (p - 0.5) * 2)
    return _mix(color, CRIMSON_DEEP, min(max(float(darken), 0.0), 1.0))


# --- The continuous parameter vector -------------------------------------------------------
@dataclass(frozen=True)
class CoverIdea:
    """Every value is continuous (0..1 or -1..1); the renderer maps them to pixels."""

    seed: str
    # structure
    order: float          # < 0.5: name above the photo · >= 0.5: photo above the name
    anchor: float         # 0 = block at the top of the safe band · 1 = at the bottom
    photo_share: float    # share of the safe height given to the photo (0.40 .. 0.62)
    # name: position, alignment, size
    align: float          # 0 = left-aligned at the margin · 1 = centred
    name_scale: float     # 0.80 .. 1.0 of the largest size that fits
    name_shift: float     # -1..1 → ±60 px vertical nudge of the name inside its zone
    # the coloured rule (الخط الملوّن)
    rule: float           # > 0.45 draws the rule
    rule_len: float       # 0..1 → 120 .. 340 px
    rule_thick: float     # 0..1 → 1 .. 6 px
    rule_color: float     # 0..1 position on the red ramp
    # colour (اللون)
    red: float            # 0..1 position on the red ramp for the photo treatment
    tone_kind: float      # < 0.5 duotone · >= 0.5 red wash over the natural photo
    tone_strength: float  # duotone: shadow depth · wash: 0.50 .. 0.85 blend
    name_color: float     # >= 0.75 → the name is set in the red, else ink
    # zoom (الزوم)
    zoom: float           # 0..1 → 1.00 .. 1.60 crop zoom of the real image
    focus_x: float        # 0..1 horizontal crop focus
    focus_y: float        # 0..1 vertical crop focus
    # frame (الإطار)
    frame_inset: float    # 0..1 → 48 .. 96 px
    frame_thick: float    # 0..1 → 1 .. 4 px
    frame_color: float    # 0..1 hairline → red
    plate: float          # > 0.35 draws the offset hairline plate around the photo
    plate_dx: float       # -1..1 → ±30 px
    plate_dy: float       # -1..1 → ±30 px
    margin_x: float       # 0..1 → 96 .. 200 px side margin (photo and name width)
    # ornaments (الزخارف) — hairline only, palette only, never text
    ornament: float       # <0.45 none · <0.5875 corner ticks · <0.725 double rule · <0.8625 diamond · else second plate
    ornament_size: float  # 0..1
    ornament_shift: float  # -1..1 → ±24 px

    def red_rgb(self) -> tuple[int, int, int]:
        return red_color(self.red)

    def rule_rgb(self) -> tuple[int, int, int]:
        return red_color(self.rule_color)

    def frame_rgb(self) -> tuple[int, int, int]:
        return _mix(HAIRLINE, self.red_rgb(), self.frame_color)

    def name_rgb(self) -> tuple[int, int, int]:
        return self.red_rgb() if self.name_color >= 0.75 else INK

    def tone(self) -> str:
        return "duotone" if self.tone_kind < 0.5 else "red-wash"

    def ornament_kind(self) -> str:
        o = self.ornament
        if o < 0.45:
            return "none"
        if o < 0.5875:
            return "corner-ticks"
        if o < 0.725:
            return "double-rule"
        if o < 0.8625:
            return "diamond"
        return "second-plate"

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


_CONTINUOUS = tuple(f.name for f in fields(CoverIdea) if f.name != "seed")


def generate_idea(seed: str, attempt: int = 0) -> CoverIdea:
    """Deterministic continuous parameter vector for ``seed`` (same seed -> same idea)."""
    digest = hashlib.sha256(f"{seed}|{attempt}".encode("utf-8")).digest()
    rng = np.random.default_rng(int.from_bytes(digest[:8], "big"))
    values = {name: float(rng.random()) for name in _CONTINUOUS}
    for name in ("name_shift", "plate_dx", "plate_dy", "ornament_shift"):
        values[name] = float(rng.random()) * 2.0 - 1.0
    return CoverIdea(seed=str(seed), **values)


def idea_distance(a: CoverIdea | dict[str, Any], b: CoverIdea | dict[str, Any]) -> float:
    """RMS distance over the continuous values (0 = identical, ~0.5 = unrelated)."""
    av = a.as_dict() if isinstance(a, CoverIdea) else a
    bv = b.as_dict() if isinstance(b, CoverIdea) else b
    total = 0.0
    for name in _CONTINUOUS:
        try:
            total += (float(av.get(name, 0.0)) - float(bv.get(name, 0.0))) ** 2
        except (TypeError, ValueError):
            total += 1.0
    return math.sqrt(total / len(_CONTINUOUS))


def too_close(idea: CoverIdea, others: Iterable[CoverIdea | dict[str, Any]], threshold: float = 0.22) -> bool:
    return any(idea_distance(idea, other) < threshold for other in others)


# --- Image treatment: zoom / focus + RED ------------------------------------------------------
def zoom_focus_crop(image: Image.Image, zoom: float, fx: float, fy: float) -> Image.Image:
    """Crop a 1/zoom window of the image positioned by the focus point (0..1, 0..1)."""
    src = image.convert("RGB")
    sw, sh = src.size
    z = min(max(float(zoom), 1.0), 1.6)
    w, h = max(1, int(round(sw / z))), max(1, int(round(sh / z)))
    x = int(round((sw - w) * min(max(float(fx), 0.0), 1.0)))
    y = int(round((sh - h) * min(max(float(fy), 0.0), 1.0)))
    return src.crop((x, y, x + w, y + h))


def cover_crop_into(image: Image.Image, box: tuple[int, int, int, int]) -> Image.Image:
    w, h = box[2] - box[0], box[3] - box[1]
    src = image.convert("RGB")
    sw, sh = src.size
    scale = max(w / sw, h / sh)
    nw, nh = max(w, int(round(sw * scale))), max(h, int(round(sh * scale)))
    resized = src.resize((nw, nh), Image.LANCZOS)
    x, y = (nw - w) // 2, (nh - h) // 2
    return resized.crop((x, y, x + w, y + h))


def _duotone(image: Image.Image, shadow: tuple[int, int, int], mid: tuple[int, int, int]) -> Image.Image:
    """Shadows ``shadow``, midtones ``mid``, highlights paper — the red treatment of the reference cover."""
    gray = ImageOps.autocontrast(image.convert("L"), cutoff=1)
    levels = np.arange(256, dtype=np.float64) / 255.0
    stops_t = np.array([0.0, 0.55, 1.0])
    channels = []
    for c in range(3):
        stops_v = np.array([shadow[c], mid[c], PAPER[c]], dtype=np.float64)
        lut = np.interp(levels, stops_t, stops_v).astype(np.uint8)
        channels.append(gray.point(lut.tolist()))
    return Image.merge("RGB", channels)


def _red_wash(image: Image.Image, color: tuple[int, int, int], strength: float) -> Image.Image:
    """Natural photo multiplied by the red, blended back by ``strength`` — red stays dominant."""
    natural = ImageOps.autocontrast(image.convert("RGB"), cutoff=1)
    solid = Image.new("RGB", natural.size, color)
    multiplied = ImageChops.multiply(natural, solid)
    return Image.blend(natural, multiplied, min(max(float(strength), 0.0), 1.0))


def treat_photo(image: Image.Image, idea: CoverIdea) -> Image.Image:
    """zoom + focus, then the red treatment chosen by the idea."""
    zoomed = zoom_focus_crop(image, 1.0 + 0.6 * idea.zoom, idea.focus_x, idea.focus_y)
    if idea.tone_kind < 0.5:
        return _duotone(zoomed, red_color(idea.red, darken=0.35 + 0.65 * idea.tone_strength), red_color(idea.red))
    return _red_wash(zoomed, red_color(idea.red), 0.5 + 0.35 * idea.tone_strength)


# --- Geometry ----------------------------------------------------------------------------------
@dataclass(frozen=True)
class IdeaLayout:
    name_lines: tuple[str, ...]
    name_size: int
    name_step: int
    name_cap_top: int
    name_cap_h: int
    name_box: tuple[int, int, int, int]          # (left, cap-top, right, cap-bottom)
    name_x_center: float                          # x of each line's anchor (centre or left edge)
    name_anchor: str                              # "ms" (centred) or "ls" (left)
    rule: tuple[int, int, int, int] | None
    photo: tuple[int, int, int, int]
    plate: tuple[int, int, int, int] | None
    frame: tuple[int, int, int, int]
    ornament: str
    ornament_box: tuple[int, int, int, int]

    def key_boxes(self) -> list[tuple[int, int, int, int]]:
        return [self.name_box, self.photo]


def fit_name(name: str, idea: CoverIdea, max_width: int) -> tuple[list[str], int, ImageFont.FreeTypeFont]:
    """Balanced lines at the largest size that fits, scaled down by ``idea.name_scale``."""
    words = re.sub(r"\s+", " ", str(name or "")).strip().upper().split(" ")
    if not words or not any(words):
        raise ValueError("big name is empty")
    sizes = list(range(204, 60, -4))
    base_size = None
    for size in sizes:
        font = _load_font(size)
        if break_balanced_lines(words, TITLE_MAX_LINES, max_width, font):
            base_size = size
            break
    if base_size is None:
        raise ValueError("the big name does not fit")
    target = int(round(base_size * (0.80 + 0.20 * min(max(idea.name_scale, 0.0), 1.0))))
    target = max(64, min(target, base_size))
    while target >= 64:
        font = _load_font(target)
        lines = break_balanced_lines(words, TITLE_MAX_LINES, max_width, font)
        if lines:
            return lines, target, font
        target -= 4
    raise ValueError("the big name does not fit")


def compute_idea_layout(idea: CoverIdea, name: str) -> IdeaLayout:
    """Map the continuous values to pixels; raise ValueError when a rule is violated (caller re-rolls)."""
    margin = int(round(_lerp(96, 200, idea.margin_x)))
    left, right = margin, CANVAS_W - margin
    width = right - left
    lines, size, font = fit_name(name, idea, width)
    bbox = font.getbbox("H")
    cap_top, cap_h = int(bbox[1]), int(bbox[3] - bbox[1])
    step = int(round(cap_h * 1.08))
    name_h = (len(lines) - 1) * step + cap_h

    photo_h = int(round(SAFE_H * (0.40 + 0.22 * idea.photo_share)))
    has_rule = idea.rule > 0.45
    rule_len = int(round(_lerp(120, 340, idea.rule_len)))
    rule_thick = int(round(_lerp(1, 6, idea.rule_thick)))
    rule_gap_above, rule_gap_below = 22, 26
    rule_block = (rule_gap_above + rule_thick + rule_gap_below) if has_rule else 0
    gap = 48

    total = name_h + gap + photo_h + rule_block
    slack = SAFE_H - total
    if slack < 0:
        raise ValueError("the composition does not fit the grid-safe band")
    y = GRID_SAFE_TOP + int(round(slack * idea.anchor))
    nudge = int(round(idea.name_shift * 60))

    rule: tuple[int, int, int, int] | None = None
    if idea.order < 0.5:
        name_top = y + nudge
        cursor = y + name_h
        if has_rule:
            rule = (CANVAS_W // 2 - rule_len // 2, cursor + rule_gap_above,
                    CANVAS_W // 2 + rule_len // 2, cursor + rule_gap_above + rule_thick)
            cursor += rule_block
        photo = (left, cursor + gap, right, cursor + gap + photo_h)
    else:
        photo = (left, y, right, y + photo_h)
        name_top = y + photo_h + gap + nudge
        if has_rule:
            ry = name_top + name_h + rule_gap_above
            rule = (CANVAS_W // 2 - rule_len // 2, ry, CANVAS_W // 2 + rule_len // 2, ry + rule_thick)

    name_box = (left, name_top, right, name_top + name_h)
    plate = None
    if idea.plate > 0.35:
        dx, dy = int(round(idea.plate_dx * 30)), int(round(idea.plate_dy * 30))
        plate = (photo[0] + dx, photo[1] + dy, photo[2] + dx, photo[3] + dy)
    frame_inset = int(round(_lerp(48, 96, idea.frame_inset)))
    frame = (frame_inset, frame_inset, CANVAS_W - frame_inset, CANVAS_H - frame_inset)

    ornament_kind = idea.ornament_kind()
    osize = int(round(_lerp(16, 40, idea.ornament_size)))
    oshift = int(round(idea.ornament_shift * 24))
    if ornament_kind == "corner-ticks":
        ornament_box = (photo[0] - osize - 10, photo[1] - osize - 10, photo[2] + osize + 10, photo[3] + osize + 10)
    elif ornament_kind in {"double-rule", "diamond"}:
        base = rule if rule else (CANVAS_W // 2 - 80, name_box[3] + 22, CANVAS_W // 2 + 80, name_box[3] + 25)
        ornament_box = (base[0] - 40, base[1] + 10 + oshift, base[2] + 40, base[3] + 28 + oshift)
    elif ornament_kind == "second-plate":
        dx, dy = -int(round(idea.plate_dx * 30)), -int(round(idea.plate_dy * 30))
        ornament_box = (photo[0] + dx, photo[1] + dy, photo[2] + dx, photo[3] + dy)
    else:
        ornament_box = (0, 0, 0, 0)

    layout = IdeaLayout(
        name_lines=tuple(lines), name_size=size, name_step=step, name_cap_top=cap_top, name_cap_h=cap_h,
        name_box=name_box, name_x_center=CANVAS_W // 2, name_anchor="ms",
        rule=rule, photo=photo, plate=plate, frame=frame, ornament=ornament_kind, ornament_box=ornament_box,
    )
    validate_idea_layout(layout, idea)
    return layout


def validate_idea_layout(layout: IdeaLayout, idea: CoverIdea) -> None:
    """Hard rules: everything key inside the grid-safe band, photo big enough, no overlap, plate inside the canvas."""
    for box in (layout.name_box, layout.photo):
        l, t, r, b = box
        if t < GRID_SAFE_TOP or b > GRID_SAFE_BOTTOM or l < 0 or r > CANVAS_W:
            raise ValueError("an element escapes the TikTok grid-safe zone")
    if layout.photo[2] - layout.photo[0] < PHOTO_MIN_W or layout.photo[3] - layout.photo[1] < PHOTO_MIN_H:
        raise ValueError("the real image is too small")
    if layout.name_box[3] > layout.photo[1] and layout.photo[3] > layout.name_box[1]:
        raise ValueError("the name overlaps the real image")
    if layout.rule and layout.rule[1] < GRID_SAFE_TOP or (layout.rule and layout.rule[3] > GRID_SAFE_BOTTOM):
        raise ValueError("the rule escapes the grid-safe zone")
    if layout.plate and (min(layout.plate) < 0 or layout.plate[2] > CANVAS_W or layout.plate[3] > CANVAS_H):
        raise ValueError("the plate escapes the canvas")
    if idea.align < 0.5 and layout.name_box[2] - layout.name_box[0] < 400:
        raise ValueError("left alignment needs a wider name box")


# --- Rendering --------------------------------------------------------------------------------
def render_idea_cover(photo: Image.Image | Path | str | None, name: str, out_path: Path | str,
                     idea: CoverIdea, layout: IdeaLayout | None = None) -> dict[str, Any]:
    """Render the 1080x1920 poster for one continuous idea: paper, RED real image, thin frame, big name."""
    name = re.sub(r"\s+", " ", str(name or "")).strip().upper()
    layout = layout or compute_idea_layout(idea, name)
    font = _load_font(layout.name_size)

    canvas = _paper(CANVAS_W, CANVAS_H, seed=abs(hash(idea.seed)) % 9973)
    draw = ImageDraw.Draw(canvas)

    if photo is not None:
        with (Image.open(photo) if not isinstance(photo, Image.Image) else photo) as src:
            treated = treat_photo(src, idea)
        canvas.paste(cover_crop_into(treated, layout.photo), (layout.photo[0], layout.photo[1]))

    # frame + plate
    draw.rectangle(layout.frame, outline=idea.frame_rgb(), width=int(round(_lerp(1, 4, idea.frame_thick))))
    if layout.plate:
        draw.rectangle(layout.plate, outline=idea.red_rgb(), width=2)

    # the coloured rule
    if layout.rule:
        draw.rectangle(layout.rule, fill=idea.rule_rgb())

    # ornaments (hairline, palette only)
    ocolor = idea.frame_rgb()
    if layout.ornament == "corner-ticks":
        l, t, r, b = layout.ornament_box
        s = max(12, (r - l) // 12)
        for (x, y, dx, dy) in ((l, t, 1, 1), (r, t, -1, 1), (l, b, 1, -1), (r, b, -1, -1)):
            draw.line((x, y, x + dx * s, y), fill=ocolor, width=2)
            draw.line((x, y, x, y + dy * s), fill=ocolor, width=2)
    elif layout.ornament == "double-rule":
        l, t, r, _b = layout.ornament_box
        y = t + (layout.rule[3] - layout.rule[1] if layout.rule else 3) + 12
        draw.rectangle((l, y, r, y + 1), fill=ocolor)
    elif layout.ornament == "diamond":
        cx = (layout.ornament_box[0] + layout.ornament_box[2]) // 2
        cy = (layout.ornament_box[1] + layout.ornament_box[3]) // 2
        d = max(6, int(round(_lerp(6, 14, idea.ornament_size))))
        draw.polygon([(cx, cy - d), (cx + d, cy), (cx, cy + d), (cx - d, cy)], fill=idea.rule_rgb())
    elif layout.ornament == "second-plate":
        draw.rectangle(layout.ornament_box, outline=_mix(HAIRLINE, PAPER, 0.35), width=1)

    # the big name: continuous alignment (left edge -> centred), baseline-anchored for exact cap spacing
    for i, line in enumerate(layout.name_lines):
        baseline = layout.name_box[1] + layout.name_cap_h + i * layout.name_step
        if idea.align >= 0.999:
            draw.text((CANVAS_W // 2, baseline), line, font=font, fill=idea.name_rgb(), anchor="ms")
        else:
            width = _measure(line, font)
            x = _lerp(layout.name_box[0], CANVAS_W // 2 - width / 2, idea.align)
            draw.text((x, baseline), line, font=font, fill=idea.name_rgb(), anchor="ls")

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)
    return {
        "cover_path": str(out_path), "name": name, "name_lines": list(layout.name_lines),
        "name_size": layout.name_size, "tone": idea.tone(), "canvas": [CANVAS_W, CANVAS_H],
        "idea": idea.as_dict(), "ornament": layout.ornament,
        "layout": {"name_box": list(layout.name_box), "photo": list(layout.photo),
                   "rule": list(layout.rule) if layout.rule else None, "plate": list(layout.plate) if layout.plate else None,
                   "frame": list(layout.frame)},
        "cover_sha256": _sha256(out_path),
    }


def _sha256(path: Path | str) -> str:
    import hashlib

    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def compose_idea(seed: str, name: str, avoid: Sequence[CoverIdea | dict[str, Any]] = (), attempts: int = 24,
                 threshold: float = 0.22) -> tuple[CoverIdea, IdeaLayout]:
    """Find a valid, non-repeating idea for ``seed``: re-roll on geometry violations or near-repeats."""
    tried: list[CoverIdea] = []
    last_error: Exception | None = None
    for attempt in range(attempts):
        idea = generate_idea(seed, attempt)
        try:
            layout = compute_idea_layout(idea, name)
        except ValueError as exc:
            last_error = exc
            continue
        if too_close(idea, list(avoid) + tried, threshold):
            continue
        return idea, layout
    raise ValueError(f"no valid new idea for {seed!r} after {attempts} attempts: {last_error}")

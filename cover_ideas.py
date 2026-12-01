#!/usr/bin/env python3
"""Generative "new idea" covers for BEHIND THE CURTAIN — one NEW composition per NEW video.

Owner (2026-12-01): the miniature must never be one fixed template and must not rotate through
a set of templates either.  Every poster is *generated* from continuous values — structure,
name position, alignment, coloured rule, colour, zoom, frame, letter size, ornaments — with the
ideas drawn from editorial / poster design (the Behance / Pinterest vocabulary: full-bleed photo
with a paper band, Swiss column layouts, diptychs, arches and circles, inverted colour bands,
vertical typography, oversized typographic posters, archival stamps), while keeping what makes
the miniature recognisable: paper, a REAL archival image treated in RED, one thin hairline
frame and the big Cinzel story name.  No AI visuals, no text except the name.

Everything is deterministic: the same seed (story id + real photo) always yields the same
poster; the generator also refuses a composition too close to the last few published ideas,
so consecutive covers never look alike.

Geometry rules (hard, re-rolled until satisfied):
  * every photo piece and the name block inside TikTok's 3:4 grid-safe band (y 240..1680, x 0..1080)
  * each family's minimum piece size, name at most 3 balanced lines (2 for vertical typography)
  * the name never overlaps a photo piece, except in the two families built on an overlapping band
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
    TITLE_MAX_LINES, _load_font, _paper, break_balanced_lines,
)

ROOT = Path(__file__).resolve().parent
TITLE_FONT = ROOT / "fonts" / "Cinzel-Var.ttf"

# --- Red ramp: the colour dimension is a continuous position on a three-stop red ramp -------
REDS = ((128, 22, 30), (92, 12, 20), (176, 34, 38))       # crimson -> oxblood -> scarlet
PHOTO_MIN_W, PHOTO_MIN_H = 640, 520                        # minimum for a standard rectangular piece
SAFE_H = GRID_SAFE_BOTTOM - GRID_SAFE_TOP                   # 1440

# --- Structure families (editorial / poster vocabulary) -------------------------------------
FAMILIES = (
    "poster",        # name + rule + photo stacked (the Berlin Blockade look)
    "fullbleed",     # photo fills the safe band, paper band carrying the name overlaps an edge
    "column",        # Swiss column: name in a narrow column, vertical coloured bar, photo beside
    "diptych",       # the photo split in two bands, two treatments / two zooms, crimson gap
    "arch",          # the photo masked as an arch or a circle, hairline outline + offset plate
    "band",          # solid crimson band across a full-bleed photo, name inverted in paper
    "vertical",      # the name set vertically along one edge, photo beside
    "typographic",   # oversized name, photo reduced to a strip
)
ORNAMENTS = ("none", "corner-ticks", "double-rule", "diamond", "second-plate", "stamp")
OVERLAPPING_FAMILIES = {"fullbleed", "band"}


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * min(max(float(t), 0.0), 1.0)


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
    image_source: float   # < 0.55 sourced archival photo · >= 0.55 AI-generated period photo (owner: "add AI, keep the method")
    family: float         # position on the structure-family axis (see FAMILIES)
    # structure
    order: float          # < 0.5: name above the photo · >= 0.5: photo above the name (or column left/right)
    anchor: float         # 0 = block at the top of the safe band · 1 = at the bottom
    photo_share: float    # share of the safe height given to the photo
    split: float          # family-specific split: column width / diptych ratio / band proportion
    gap: float            # diptych gap 8 .. 24 px
    shape: float          # arch (< 0.5) or circle (>= 0.5) for the arch family
    band: float           # band height 200 .. 340 px (fullbleed / band families)
    # name: position, alignment, size
    align: float          # 0 = left-aligned at the margin · 1 = centred (or right edge in a column)
    name_scale: float     # 0.80 .. 1.0 of the largest size that fits
    name_shift: float     # -1..1 → ±40 px vertical nudge of the name inside its zone
    # the coloured rule (الخط الملوّن)
    rule: float           # > 0.45 draws the rule
    rule_len: float       # 0..1 → 120 .. 340 px
    rule_thick: float     # 0..1 → 1 .. 6 px
    rule_color: float     # 0..1 position on the red ramp
    bar: float            # column family: vertical bar thickness 2 .. 10 px
    # colour (اللون)
    red: float            # 0..1 position on the red ramp for the photo treatment
    tone_kind: float      # < 0.40 duotone · < 0.75 red wash · else halftone dots
    tone_strength: float  # duotone: shadow depth · wash: 0.50 .. 0.85 blend · halftone: dot gain
    name_color: float     # >= 0.75 → the name is set in the red, else ink (band family: always paper)
    # zoom (الزوم) of the main piece and of a second piece when the family has one
    zoom: float           # 0..1 → 1.00 .. 1.60 crop zoom
    focus_x: float
    focus_y: float
    zoom2: float
    focus2_x: float
    focus2_y: float
    # frame (الإطار)
    frame_inset: float    # 0..1 → 48 .. 96 px
    frame_thick: float    # 0..1 → 1 .. 4 px
    frame_color: float    # 0..1 hairline → red
    plate: float          # > 0.35 draws the offset hairline plate around the photo
    plate_dx: float       # -1..1 → ±30 px
    plate_dy: float       # -1..1 → ±30 px
    margin_x: float       # 0..1 → side margins (family-specific range)
    # ornaments (الزخارف) — hairline only, palette only, never text
    ornament: float       # see ORNAMENTS bands below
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
        if self.tone_kind < 0.40:
            return "duotone"
        return "red-wash" if self.tone_kind < 0.75 else "halftone"

    def second_tone(self) -> str:
        """Diptych: the other band gets a different treatment of the same red."""
        return {"duotone": "red-wash", "red-wash": "halftone", "halftone": "duotone"}[self.tone()]

    def image_source_name(self) -> str:
        return "ai" if self.image_source >= 0.55 else "archival"

    def family_name(self) -> str:
        index = min(int(self.family * len(FAMILIES)), len(FAMILIES) - 1)
        return FAMILIES[index]

    def ornament_kind(self) -> str:
        o = self.ornament
        bands = (0.35, 0.50, 0.62, 0.74, 0.86, 1.01)
        for name, upper in zip(ORNAMENTS, bands):
            if o < upper:
                return name
        return "none"

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


_CONTINUOUS = tuple(f.name for f in fields(CoverIdea) if f.name != "seed")
_SIGNED = ("name_shift", "plate_dx", "plate_dy", "ornament_shift")


def generate_idea(seed: str, attempt: int = 0) -> CoverIdea:
    """Deterministic continuous parameter vector for ``seed`` (same seed -> same idea)."""
    digest = hashlib.sha256(f"{seed}|{attempt}".encode("utf-8")).digest()
    rng = np.random.default_rng(int.from_bytes(digest[:8], "big"))
    values = {name: float(rng.random()) for name in _CONTINUOUS}
    for name in _SIGNED:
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
    w, h = min(w, sw), min(h, sh)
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


def _halftone(image: Image.Image, color: tuple[int, int, int], strength: float, cell: int = 6) -> Image.Image:
    """Newspaper-style red dot screen on paper: dot radius follows darkness (gamma-curved) × gain (editorial poster look)."""
    gray = np.asarray(ImageOps.autocontrast(image.convert("L"), cutoff=1), dtype=np.float64) / 255.0
    h, w = gray.shape
    H, W = (h // cell) * cell, (w // cell) * cell
    gray = gray[:H, :W]
    brightness = gray.reshape(H // cell, cell, W // cell, cell).mean(axis=(1, 3))
    gain = 0.85 + 0.30 * min(max(float(strength), 0.0), 1.0)
    radius = (1.0 - brightness) * gain * (cell / 2.0) * 1.6          # mid-tones ~50 % coverage, shadows run solid
    yy, xx = np.mgrid[0:H, 0:W]
    oy = (yy % cell) - (cell - 1) / 2.0
    ox = (xx % cell) - (cell - 1) / 2.0
    r = radius[yy // cell, xx // cell]
    dots = (ox * ox + oy * oy) <= (r * r)
    arr = np.array(PAPER, dtype=np.uint8).reshape(1, 1, 3).repeat(H, axis=0).repeat(W, axis=1)
    arr[dots] = color
    if (H, W) != (h, w):                                   # keep the exact source size (the screen is cell-aligned)
        return Image.fromarray(arr, "RGB").resize((w, h), Image.NEAREST)
    return Image.fromarray(arr, "RGB")


def treat(image: Image.Image, tone: str, red: float, strength: float) -> Image.Image:
    if tone == "red-wash":
        return _red_wash(image, red_color(red), 0.5 + 0.35 * min(max(strength, 0.0), 1.0))
    if tone == "halftone":
        return _halftone(image, red_color(red), strength)
    return _duotone(image, red_color(red, darken=0.35 + 0.65 * min(max(strength, 0.0), 1.0)), red_color(red))


def treat_photo(image: Image.Image, idea: CoverIdea) -> Image.Image:
    """zoom + focus, then the red treatment chosen by the idea (kept for callers of the first version)."""
    return treat(zoom_focus_crop(image, 1.0 + 0.6 * idea.zoom, idea.focus_x, idea.focus_y), idea.tone(), idea.red, idea.tone_strength)


# --- Geometry ----------------------------------------------------------------------------------
@dataclass(frozen=True)
class PhotoPiece:
    box: tuple[int, int, int, int]
    zoom: float
    fx: float
    fy: float
    tone: str
    strength: float
    shape: str                      # "rect" | "arch" | "circle"
    min_w: int
    min_h: int


@dataclass(frozen=True)
class NameSpec:
    lines: tuple[str, ...]
    size: int
    step: int
    cap_h: int
    anchors: tuple[tuple[float, float], ...]   # per line: (x, baseline)
    anchor_mode: str                             # "ms" (centred on x) or "ls" (left edge at x)
    color: tuple[int, int, int]
    box: tuple[int, int, int, int]
    rotation: int                                # 0 or 90 (vertical family)
    rotation_box: tuple[int, int, int, int] | None


@dataclass(frozen=True)
class IdeaLayout:
    family: str
    pieces: tuple[PhotoPiece, ...]
    name: NameSpec
    fills: tuple[tuple[tuple[int, int, int, int], tuple[int, int, int]], ...]   # drawn after the photo pieces
    rules: tuple[tuple[tuple[int, int, int, int], tuple[int, int, int]], ...]   # thin coloured lines / bars
    plates: tuple[tuple[tuple[int, int, int, int], tuple[int, int, int], str], ...]  # (box, color, shape)
    frame: tuple[int, int, int, int]
    frame_color: tuple[int, int, int]
    frame_width: int
    ornament: str
    ornament_box: tuple[int, int, int, int]
    ornament_color: tuple[int, int, int]
    allow_overlap: bool

    @property
    def name_box(self) -> tuple[int, int, int, int]:
        return self.name.box

    @property
    def photo(self) -> tuple[int, int, int, int]:
        return self.pieces[0].box

    @property
    def name_lines(self) -> tuple[str, ...]:
        return self.name.lines

    def key_boxes(self) -> list[tuple[int, int, int, int]]:
        return [self.name.box] + [piece.box for piece in self.pieces]


def _metrics(font: ImageFont.FreeTypeFont) -> tuple[int, int]:
    bbox = font.getbbox("H")
    return int(bbox[1]), int(bbox[3] - bbox[1])          # (cap_top, cap_h)


def fit_name(name: str, idea: CoverIdea, max_width: int, max_lines: int = TITLE_MAX_LINES,
             scale_floor: float = 0.80, min_size: int = 64) -> tuple[list[str], int, ImageFont.FreeTypeFont]:
    """Balanced lines at the largest size that fits, scaled down continuously by ``idea.name_scale``."""
    words = re.sub(r"\s+", " ", str(name or "")).strip().upper().split(" ")
    if not words or not any(words):
        raise ValueError("big name is empty")
    base_size = None
    for size in range(204, min_size - 4, -4):
        font = _load_font(size)
        if break_balanced_lines(words, max_lines, max_width, font):
            base_size = size
            break
    if base_size is None:
        raise ValueError("the big name does not fit")
    target = max(min_size, min(int(round(base_size * (scale_floor + (1.0 - scale_floor) * idea.name_scale))), base_size))
    while target >= min_size:
        font = _load_font(target)
        lines = break_balanced_lines(words, max_lines, max_width, font)
        if lines:
            return lines, target, font
        target -= 4
    raise ValueError("the big name does not fit")


def _name_block_height(lines: Sequence[str], font: ImageFont.FreeTypeFont) -> tuple[int, int, int]:
    _cap_top, cap_h = _metrics(font)
    step = int(round(cap_h * 1.08))
    return (len(lines) - 1) * step + cap_h, step, cap_h


def _name_spec(idea: CoverIdea, lines: Sequence[str], font: ImageFont.FreeTypeFont, size: int,
               box: tuple[int, int, int, int], color: tuple[int, int, int], centre_on_canvas: bool = True,
               rotation: int = 0, rotation_box: tuple[int, int, int, int] | None = None) -> NameSpec:
    name_h, step, cap_h = _name_block_height(lines, font)
    left, top, right, _bottom = box
    anchors: list[tuple[float, float]] = []
    for index, line in enumerate(lines):
        baseline = top + cap_h + index * step
        if idea.align >= 0.999 and centre_on_canvas:
            anchors.append((CANVAS_W / 2.0, float(baseline)))
        else:
            width = float(font.getlength(line))
            start = (CANVAS_W / 2.0 - width / 2.0) if centre_on_canvas else float(right - width)
            x = _lerp(float(left), start, idea.align)
            anchors.append((x, float(baseline)))
    mode = "ms" if (idea.align >= 0.999 and centre_on_canvas) else "ls"
    return NameSpec(lines=tuple(lines), size=size, step=step, cap_h=cap_h, anchors=tuple(anchors), anchor_mode=mode,
                    color=color, box=(left, top, right, top + name_h), rotation=rotation, rotation_box=rotation_box)


def _frame_of(idea: CoverIdea) -> tuple[tuple[int, int, int, int], tuple[int, int, int], int]:
    inset = int(round(_lerp(48, 96, idea.frame_inset)))
    return ((inset, inset, CANVAS_W - inset, CANVAS_H - inset), idea.frame_rgb(), int(round(_lerp(1, 4, idea.frame_thick))))


def _plate_of(idea: CoverIdea, box: tuple[int, int, int, int], shape: str = "rect") -> tuple[tuple[tuple[int, int, int, int], tuple[int, int, int], str], ...]:
    if idea.plate <= 0.35:
        return ()
    dx, dy = int(round(idea.plate_dx * 30)), int(round(idea.plate_dy * 30))
    shifted = (box[0] + dx, box[1] + dy, box[2] + dx, box[3] + dy)
    return ((shifted, idea.red_rgb(), shape),)


def _rule_of(idea: CoverIdea, cx: int, y: int) -> tuple[tuple[int, int, int, int], tuple[int, int, int]] | None:
    if idea.rule <= 0.45:
        return None
    length = int(round(_lerp(120, 340, idea.rule_len)))
    thick = max(1, int(round(_lerp(1, 6, idea.rule_thick))))
    return ((cx - length // 2, y, cx + length // 2, y + thick), idea.rule_rgb())


def _ornament_box_of(idea: CoverIdea, kind: str, photo: tuple[int, int, int, int],
                     rule: tuple[int, int, int, int] | None, name_bottom: int) -> tuple[int, int, int, int]:
    size = int(round(_lerp(16, 40, idea.ornament_size)))
    shift = int(round(idea.ornament_shift * 24))
    if kind == "corner-ticks":
        return (photo[0] - size - 10, photo[1] - size - 10, photo[2] + size + 10, photo[3] + size + 10)
    if kind in {"double-rule", "diamond"}:
        base = rule if rule else (CANVAS_W // 2 - 80, name_bottom + 22, CANVAS_W // 2 + 80, name_bottom + 25)
        return (base[0] - 40, base[1] + 10 + shift, base[2] + 40, base[3] + 28 + shift)
    if kind == "second-plate":
        dx, dy = -int(round(idea.plate_dx * 30)), -int(round(idea.plate_dy * 30))
        return (photo[0] + dx, photo[1] + dy, photo[2] + dx, photo[3] + dy)
    if kind == "stamp":
        radius = int(round(_lerp(56, 110, idea.ornament_size)))
        cx = photo[0] + radius + 24 if idea.order < 0.5 else photo[2] - radius - 24
        cy = photo[1] - radius - 30 + shift
        return (cx - radius, cy - radius, cx + radius, cy + radius)
    return (0, 0, 0, 0)


def _stacked_cursor(idea: CoverIdea, name_h: int, photo_h: int, rule_block: int, gap: int = 48,
                    nudge_limit: int = 40) -> tuple[int, int]:
    """(block top, name nudge) for a name + photo stack inside the safe band."""
    total = name_h + gap + photo_h + rule_block
    slack = SAFE_H - total
    if slack < 0:
        raise ValueError("the composition does not fit the grid-safe band")
    top = GRID_SAFE_TOP + int(round(slack * idea.anchor))
    nudge = int(round(max(-1.0, min(1.0, idea.name_shift)) * nudge_limit))
    nudge = max(-min(top - GRID_SAFE_TOP, nudge_limit), min(nudge, nudge_limit, GRID_SAFE_BOTTOM - (top + total)))
    return top, nudge


def _layout_poster(idea: CoverIdea, name: str) -> IdeaLayout:
    margin = int(round(_lerp(96, 200, idea.margin_x)))
    left, right = margin, CANVAS_W - margin
    lines, size, font = fit_name(name, idea, right - left)
    name_h, _step, _cap = _name_block_height(lines, font)
    photo_h = int(round(SAFE_H * (0.40 + 0.22 * idea.photo_share)))
    rule_block = 48 if idea.rule > 0.45 else 0
    top, nudge = _stacked_cursor(idea, name_h, photo_h, rule_block)
    rules: list[tuple[tuple[int, int, int, int], tuple[int, int, int]]] = []
    if idea.order < 0.5:
        name_box = (left, top + nudge, right, top + nudge + name_h)
        cursor = top + name_h
        rule = _rule_of(idea, CANVAS_W // 2, cursor + 22)
        if rule:
            rules.append(rule)
            cursor += rule_block
        photo = (left, cursor + 48, right, cursor + 48 + photo_h)
    else:
        photo = (left, top, right, top + photo_h)
        name_top = top + photo_h + 48 + nudge
        name_box = (left, name_top, right, name_top + name_h)
        rule = _rule_of(idea, CANVAS_W // 2, name_top + name_h + 22)
        if rule:
            rules.append(rule)
    piece = PhotoPiece(photo, idea.zoom, idea.focus_x, idea.focus_y, idea.tone(), idea.tone_strength, "rect", PHOTO_MIN_W, PHOTO_MIN_H)
    spec = _name_spec(idea, lines, font, size, name_box, idea.name_rgb())
    frame, frame_color, frame_width = _frame_of(idea)
    ornament = idea.ornament_kind()
    return IdeaLayout("poster", (piece,), spec, (), tuple(rules), _plate_of(idea, photo), frame, frame_color, frame_width,
                      ornament, _ornament_box_of(idea, ornament, photo, rules[0][0] if rules else None, name_box[3]),
                      idea.frame_rgb(), False)


def _layout_fullbleed(idea: CoverIdea, name: str) -> IdeaLayout:
    bleed = int(round(_lerp(0, 40, idea.margin_x)))
    photo = (bleed, GRID_SAFE_TOP, CANVAS_W - bleed, GRID_SAFE_BOTTOM)
    band_h = int(round(_lerp(200, 340, idea.band)))
    lines, size, font = fit_name(name, idea, CANVAS_W - 160, scale_floor=0.70)
    name_h, _step, _cap = _name_block_height(lines, font)
    if name_h > band_h - 40:
        raise ValueError("the name does not fit the paper band")
    band_top = GRID_SAFE_TOP if idea.order < 0.5 else GRID_SAFE_BOTTOM - band_h
    name_top = band_top + (band_h - name_h) // 2
    name_box = (80, name_top, CANVAS_W - 80, name_top + name_h)
    rules: list[tuple[tuple[int, int, int, int], tuple[int, int, int]]] = []
    if idea.rule > 0.45:
        thick = max(1, int(round(_lerp(1, 6, idea.rule_thick))))
        y = band_top + band_h if idea.order < 0.5 else band_top - thick
        rules.append(((bleed, y, CANVAS_W - bleed, y + thick), idea.rule_rgb()))
    piece = PhotoPiece(photo, idea.zoom, idea.focus_x, idea.focus_y, idea.tone(), idea.tone_strength, "rect", 1000, SAFE_H)
    spec = _name_spec(idea, lines, font, size, name_box, idea.name_rgb())
    frame, frame_color, frame_width = _frame_of(idea)
    ornament = idea.ornament_kind()
    if ornament == "second-plate":
        ornament = "none"
    obox = _ornament_box_of(idea, ornament, (bleed + 40, GRID_SAFE_TOP + 40, CANVAS_W - bleed - 40, GRID_SAFE_BOTTOM - 40),
                            rules[0][0] if rules else None, name_box[3])
    return IdeaLayout("fullbleed", (piece,), spec, (((bleed, band_top, CANVAS_W - bleed, band_top + band_h), PAPER),),
                      tuple(rules), (), frame, frame_color, frame_width, ornament, obox, idea.frame_rgb(), True)


def _layout_column(idea: CoverIdea, name: str) -> IdeaLayout:
    m = int(round(_lerp(28, 56, idea.margin_x)))
    col_w = int(round(_lerp(400, 520, idea.split)))
    gap = 32
    column_left = idea.order < 0.5
    if column_left:
        col = (m, GRID_SAFE_TOP, m + col_w, GRID_SAFE_BOTTOM)
        photo = (m + col_w + gap, GRID_SAFE_TOP, CANVAS_W - m, GRID_SAFE_BOTTOM)
    else:
        photo = (m, GRID_SAFE_TOP, CANVAS_W - m - col_w - gap, GRID_SAFE_BOTTOM)
        col = (CANVAS_W - m - col_w, GRID_SAFE_TOP, CANVAS_W - m, GRID_SAFE_BOTTOM)
    lines, size, font = fit_name(name, idea, col_w, min_size=72)
    name_h, _step, _cap = _name_block_height(lines, font)
    if name_h > SAFE_H - 40:
        raise ValueError("the name does not fit the column")
    name_top = GRID_SAFE_TOP + int(round((SAFE_H - name_h) * idea.anchor)) + int(round(max(-1.0, min(1.0, idea.name_shift)) * 40))
    name_top = max(GRID_SAFE_TOP, min(name_top, GRID_SAFE_BOTTOM - name_h))
    name_box = (col[0], name_top, col[2], name_top + name_h)
    rules: list[tuple[tuple[int, int, int, int], tuple[int, int, int]]] = []
    bar_t = max(2, int(round(_lerp(2, 10, idea.bar))))
    bar_x = col[2] if column_left else col[0] - bar_t
    rules.append(((bar_x, GRID_SAFE_TOP, bar_x + bar_t, GRID_SAFE_BOTTOM), idea.rule_rgb()))
    rule = _rule_of(idea, col[0] + 60, name_top + name_h + 22) if idea.rule > 0.45 else None
    if rule:
        r = rule[0]
        rules.append((((col[0], r[1], min(r[2], col[2]), r[3]), rule[1])))
    piece = PhotoPiece(photo, idea.zoom, idea.focus_x, idea.focus_y, idea.tone(), idea.tone_strength, "rect", 400, 1200)
    spec = _name_spec(idea, lines, font, size, name_box, idea.name_rgb(), centre_on_canvas=False)
    frame, frame_color, frame_width = _frame_of(idea)
    ornament = idea.ornament_kind()
    return IdeaLayout("column", (piece,), spec, (), tuple(rules), _plate_of(idea, photo), frame, frame_color, frame_width,
                      ornament, _ornament_box_of(idea, ornament, photo, rules[-1][0] if len(rules) > 1 else None, name_box[3]),
                      idea.frame_rgb(), False)


def _layout_diptych(idea: CoverIdea, name: str) -> IdeaLayout:
    margin = int(round(_lerp(96, 200, idea.margin_x)))
    left, right = margin, CANVAS_W - margin
    lines, size, font = fit_name(name, idea, right - left)
    name_h, _step, _cap = _name_block_height(lines, font)
    total = int(round(SAFE_H * (0.55 + 0.20 * idea.photo_share)))
    gap_px = int(round(_lerp(8, 24, idea.gap)))
    ratio = _lerp(0.30, 0.70, idea.split)
    top_h = int(round((total - gap_px) * ratio))
    bot_h = total - gap_px - top_h
    if min(top_h, bot_h) < 300:
        raise ValueError("a diptych band is too small")
    rule_block = 48 if idea.rule > 0.45 else 0
    top, nudge = _stacked_cursor(idea, name_h, total, rule_block)
    rules: list[tuple[tuple[int, int, int, int], tuple[int, int, int]]] = []
    if idea.order < 0.5:
        name_box = (left, top + nudge, right, top + nudge + name_h)
        cursor = top + name_h
        if rule_block:
            rule = _rule_of(idea, CANVAS_W // 2, cursor + 22)
            rules.append(rule)
            cursor += rule_block
        y = cursor + 48
    else:
        y = top
        name_top = top + total + 48 + nudge
        name_box = (left, name_top, right, name_top + name_h)
        if rule_block:
            rules.append(_rule_of(idea, CANVAS_W // 2, name_top + name_h + 22))
    first = PhotoPiece((left, y, right, y + top_h), idea.zoom, idea.focus_x, idea.focus_y, idea.tone(), idea.tone_strength, "rect", 680, 300)
    second = PhotoPiece((left, y + top_h + gap_px, right, y + top_h + gap_px + bot_h), idea.zoom2, idea.focus2_x, idea.focus2_y,
                        idea.second_tone(), idea.tone_strength, "rect", 680, 300)
    whole = (left, y, right, y + total)
    spec = _name_spec(idea, lines, font, size, name_box, idea.name_rgb())
    frame, frame_color, frame_width = _frame_of(idea)
    ornament = idea.ornament_kind()
    return IdeaLayout("diptych", (first, second), spec, (), tuple(rules), _plate_of(idea, whole), frame, frame_color, frame_width,
                      ornament, _ornament_box_of(idea, ornament, whole, rules[0][0] if rules else None, name_box[3]),
                      idea.frame_rgb(), False)


def _layout_arch(idea: CoverIdea, name: str) -> IdeaLayout:
    margin = int(round(_lerp(120, 220, idea.margin_x)))
    left, right = margin, CANVAS_W - margin
    width = right - left
    lines, size, font = fit_name(name, idea, width)
    name_h, _step, _cap = _name_block_height(lines, font)
    rule_block = 48 if idea.rule > 0.45 else 0
    available = SAFE_H - name_h - 48 - rule_block
    shape = "arch" if idea.shape < 0.5 else "circle"
    if shape == "arch":
        height = min(int(round(width * 1.30)), available)
        if height < width // 2 + 160:
            raise ValueError("the arch is too squat")
        photo = (left, 0, right, height)                 # y filled below
        min_w, min_h = 600, 700
    else:
        diameter = min(width, available)
        if diameter < 600:
            raise ValueError("the circle is too small")
        cx = CANVAS_W // 2
        photo = (cx - diameter // 2, 0, cx + diameter // 2, diameter)
        min_w, min_h = 600, 600
    piece_h = photo[3]
    top, nudge = _stacked_cursor(idea, name_h, piece_h, rule_block)
    rules: list[tuple[tuple[int, int, int, int], tuple[int, int, int]]] = []
    if idea.order < 0.5:
        name_box = (left, top + nudge, right, top + nudge + name_h)
        cursor = top + name_h
        if rule_block:
            rule = _rule_of(idea, CANVAS_W // 2, cursor + 22)
            rules.append(rule)
            cursor += rule_block
        y = cursor + 48
    else:
        y = top
        name_top = top + piece_h + 48 + nudge
        name_box = (left, name_top, right, name_top + name_h)
        if rule_block:
            rules.append(_rule_of(idea, CANVAS_W // 2, name_top + name_h + 22))
    photo = (photo[0], y, photo[2], y + piece_h)
    piece = PhotoPiece(photo, idea.zoom, idea.focus_x, idea.focus_y, idea.tone(), idea.tone_strength, shape, min_w, min_h)
    spec = _name_spec(idea, lines, font, size, name_box, idea.name_rgb())
    frame, frame_color, frame_width = _frame_of(idea)
    ornament = idea.ornament_kind()
    if ornament == "second-plate":
        ornament = "none"
    obox = _ornament_box_of(idea, ornament, photo, rules[0][0] if rules else None, name_box[3])
    return IdeaLayout("arch", (piece,), spec, (), tuple(rules), _plate_of(idea, photo, shape), frame, frame_color, frame_width,
                      ornament, obox, idea.frame_rgb(), False)


def _layout_band(idea: CoverIdea, name: str) -> IdeaLayout:
    bleed = int(round(_lerp(0, 40, idea.margin_x)))
    photo = (bleed, GRID_SAFE_TOP, CANVAS_W - bleed, GRID_SAFE_BOTTOM)
    band_h = int(round(_lerp(200, 320, idea.band)))
    lines, size, font = fit_name(name, idea, CANVAS_W - 200, scale_floor=0.70)
    name_h, _step, _cap = _name_block_height(lines, font)
    if name_h > band_h - 40:
        raise ValueError("the name does not fit the colour band")
    band_top = GRID_SAFE_TOP + int(round((SAFE_H - band_h) * idea.anchor))
    name_top = band_top + (band_h - name_h) // 2
    name_box = (100, name_top, CANVAS_W - 100, name_top + name_h)
    piece = PhotoPiece(photo, idea.zoom, idea.focus_x, idea.focus_y, idea.tone(), idea.tone_strength, "rect", 1000, SAFE_H)
    spec = _name_spec(idea, lines, font, size, name_box, PAPER)          # inverted: paper name on the red band
    frame, frame_color, frame_width = _frame_of(idea)
    ornament = idea.ornament_kind()
    if ornament not in {"none", "corner-ticks", "stamp"}:
        ornament = "none"
    obox = _ornament_box_of(idea, ornament, (bleed + 40, GRID_SAFE_TOP + 40, CANVAS_W - bleed - 40, GRID_SAFE_BOTTOM - 40),
                            None, name_box[3])
    return IdeaLayout("band", (piece,), spec, (((bleed, band_top, CANVAS_W - bleed, band_top + band_h), idea.red_rgb()),),
                      (), (), frame, frame_color, frame_width, ornament, obox, PAPER, True)


def _fit_vertical(name: str, idea: CoverIdea, column_w: int, length: int) -> tuple[list[str], int, ImageFont.FreeTypeFont, int, int]:
    """Name for the vertical family: lines along the column (<= ``length``), stack width <= ``column_w``.

    Returns (lines, size, font, text_length, stack_height) in the UNROTATED frame; once rotated
    90° the stack height becomes the block width and the text length its height.
    """
    words = re.sub(r"\s+", " ", str(name or "")).strip().upper().split(" ")
    if not words or not any(words):
        raise ValueError("big name is empty")
    chosen = None
    for size in range(204, 60, -4):
        font = _load_font(size)
        lines = break_balanced_lines(words, 2, length, font)
        if not lines:
            continue
        block_h, _step, _cap = _name_block_height(lines, font)
        if block_h <= column_w - 12:
            chosen = (size, lines)
            break
    if chosen is None:
        raise ValueError("the vertical name does not fit the column")
    base_size, base_lines = chosen
    target = max(64, min(int(round(base_size * (0.80 + 0.20 * idea.name_scale))), base_size))
    while target >= 64:
        font = _load_font(target)
        lines = break_balanced_lines(words, 2, length, font)
        if lines:
            block_h, _step, _cap = _name_block_height(lines, font)
            if block_h <= column_w - 12:
                text_len = int(math.ceil(max(font.getlength(line) for line in lines)))
                return lines, target, font, text_len, block_h
        target -= 4
    font = _load_font(base_size)
    text_len = int(math.ceil(max(font.getlength(line) for line in base_lines)))
    block_h, _step, _cap = _name_block_height(base_lines, font)
    return base_lines, base_size, font, text_len, block_h


def _layout_vertical(idea: CoverIdea, name: str) -> IdeaLayout:
    m = int(round(_lerp(40, 72, idea.margin_x)))
    cw = int(round(_lerp(150, 230, idea.split)))
    gap = 36
    column_left = idea.order < 0.5
    rule_block = 40 if idea.rule > 0.45 else 0
    photo_h = SAFE_H - rule_block
    lines, size, font, text_len, stack_h = _fit_vertical(name, idea, cw, SAFE_H - 40)
    if text_len > SAFE_H - 40 or stack_h > cw - 12:
        raise ValueError("the vertical name does not fit the column")
    if column_left:
        col = (m, GRID_SAFE_TOP, m + cw, GRID_SAFE_BOTTOM)
        photo = (m + cw + gap, GRID_SAFE_TOP, CANVAS_W - m, GRID_SAFE_TOP + photo_h)
    else:
        photo = (m, GRID_SAFE_TOP, CANVAS_W - m - cw - gap, GRID_SAFE_TOP + photo_h)
        col = (CANVAS_W - m - cw, GRID_SAFE_TOP, CANVAS_W - m, GRID_SAFE_BOTTOM)
    block_top = GRID_SAFE_TOP + int(round((SAFE_H - text_len) * idea.anchor))
    block_left = col[0] + (cw - stack_h) // 2
    rotation_box = (block_left, block_top, block_left + stack_h, block_top + text_len)
    _cap_top, cap_h = _metrics(font)
    step = int(round(cap_h * 1.08))
    anchors = tuple((float(text_len) / 2.0, float(cap_h + index * step)) for index in range(len(lines)))   # sheet coordinates
    spec = NameSpec(lines=tuple(lines), size=size, step=step, cap_h=cap_h, anchors=anchors, anchor_mode="ms",
                    color=idea.name_rgb(), box=rotation_box, rotation=90, rotation_box=rotation_box)
    rules: list[tuple[tuple[int, int, int, int], tuple[int, int, int]]] = []
    if rule_block:
        thick = max(1, int(round(_lerp(1, 6, idea.rule_thick))))
        rules.append(((photo[0], GRID_SAFE_BOTTOM - thick, photo[2], GRID_SAFE_BOTTOM), idea.rule_rgb()))
    piece = PhotoPiece(photo, idea.zoom, idea.focus_x, idea.focus_y, idea.tone(), idea.tone_strength, "rect", 640, 1200)
    frame, frame_color, frame_width = _frame_of(idea)
    ornament = idea.ornament_kind()
    if ornament == "second-plate":
        ornament = "none"
    return IdeaLayout("vertical", (piece,), spec, (), tuple(rules), _plate_of(idea, photo), frame, frame_color, frame_width,
                      ornament, _ornament_box_of(idea, ornament, photo, rules[0][0] if rules else None, GRID_SAFE_BOTTOM),
                      idea.frame_rgb(), False)


def _layout_typographic(idea: CoverIdea, name: str) -> IdeaLayout:
    margin = int(round(_lerp(96, 160, idea.margin_x)))
    left, right = margin, CANVAS_W - margin
    lines, size, font = fit_name(name, idea, right - left, scale_floor=0.92)
    name_h, _step, _cap = _name_block_height(lines, font)
    strip_h = int(round(_lerp(300, 480, idea.photo_share)))
    rule_block = 48 if idea.rule > 0.45 else 0
    top, nudge = _stacked_cursor(idea, name_h, strip_h, rule_block)
    rules: list[tuple[tuple[int, int, int, int], tuple[int, int, int]]] = []
    if idea.order < 0.5:
        name_box = (left, top + nudge, right, top + nudge + name_h)
        cursor = top + name_h
        if rule_block:
            rule = _rule_of(idea, CANVAS_W // 2, cursor + 22)
            rules.append(rule)
            cursor += rule_block
        y = cursor + 48
    else:
        y = top
        name_top = top + strip_h + 48 + nudge
        name_box = (left, name_top, right, name_top + name_h)
        if rule_block:
            rules.append(_rule_of(idea, CANVAS_W // 2, name_top + name_h + 22))
    photo = (left, y, right, y + strip_h)
    piece = PhotoPiece(photo, idea.zoom, idea.focus_x, idea.focus_y, idea.tone(), idea.tone_strength, "rect", 740, 300)
    spec = _name_spec(idea, lines, font, size, name_box, idea.name_rgb())
    frame, frame_color, frame_width = _frame_of(idea)
    ornament = idea.ornament_kind()
    return IdeaLayout("typographic", (piece,), spec, (), tuple(rules), _plate_of(idea, photo), frame, frame_color, frame_width,
                      ornament, _ornament_box_of(idea, ornament, photo, rules[0][0] if rules else None, name_box[3]),
                      idea.frame_rgb(), False)


_LAYOUTS = {
    "poster": _layout_poster, "fullbleed": _layout_fullbleed, "column": _layout_column, "diptych": _layout_diptych,
    "arch": _layout_arch, "band": _layout_band, "vertical": _layout_vertical, "typographic": _layout_typographic,
}


def compute_idea_layout(idea: CoverIdea, name: str) -> IdeaLayout:
    """Map the continuous values to pixels; raise ValueError when a rule is violated (caller re-rolls)."""
    layout = _LAYOUTS[idea.family_name()](idea, re.sub(r"\s+", " ", str(name or "")).strip().upper())
    validate_idea_layout(layout, idea)
    return layout


def _inside_safe(box: tuple[int, int, int, int]) -> bool:
    l, t, r, b = box
    return t >= GRID_SAFE_TOP and b <= GRID_SAFE_BOTTOM and l >= 0 and r <= CANVAS_W


def validate_idea_layout(layout: IdeaLayout, idea: CoverIdea) -> None:
    """Hard rules: everything key inside the grid-safe band, pieces big enough, no overlap unless by design."""
    if not _inside_safe(layout.name.box):
        raise ValueError("the name escapes the TikTok grid-safe zone")
    for piece in layout.pieces:
        if not _inside_safe(piece.box):
            raise ValueError("a photo piece escapes the TikTok grid-safe zone")
        if piece.box[2] - piece.box[0] < piece.min_w or piece.box[3] - piece.box[1] < piece.min_h:
            raise ValueError("a photo piece is too small")
        if not layout.allow_overlap:
            n = layout.name.box
            if n[2] > piece.box[0] and piece.box[2] > n[0] and n[3] > piece.box[1] and piece.box[3] > n[1]:
                raise ValueError("the name overlaps the real image")
    if len(layout.name.lines) > TITLE_MAX_LINES:
        raise ValueError("too many name lines")
    for box, _color in layout.rules:
        if not _inside_safe(box):
            raise ValueError("a rule escapes the grid-safe zone")
    for box, _color, _shape in layout.plates:
        if min(box) < 0 or box[2] > CANVAS_W or box[3] > CANVAS_H:
            raise ValueError("the plate escapes the canvas")
    for box, _color in layout.fills:
        if min(box) < 0 or box[2] > CANVAS_W or box[3] > CANVAS_H:
            raise ValueError("a band escapes the canvas")
    if idea.align < 0.5 and layout.family == "poster" and layout.name.box[2] - layout.name.box[0] < 400:
        raise ValueError("left alignment needs a wider name box")


# --- Rendering --------------------------------------------------------------------------------
def _shape_mask(size: tuple[int, int], shape: str) -> Image.Image:
    w, h = size
    mask = Image.new("L", size, 0)
    draw = ImageDraw.Draw(mask)
    if shape == "circle":
        draw.ellipse((0, 0, w - 1, h - 1), fill=255)
    else:                                                   # arch: semicircle top + rectangle body
        r = w // 2
        draw.pieslice((0, 0, w - 1, w - 1), start=180, end=360, fill=255)
        draw.rectangle((0, r, w - 1, h - 1), fill=255)
    return mask


def _shape_outline(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int], shape: str, color: tuple[int, int, int], width: int) -> None:
    l, t, r, b = box
    if shape == "circle":
        draw.ellipse(box, outline=color, width=width)
    elif shape == "arch":
        w = r - l
        draw.arc((l, t, r - 1, t + w - 1), start=180, end=360, fill=color, width=width)
        draw.line((l, t + w // 2, l, b), fill=color, width=width)
        draw.line((r - 1, t + w // 2, r - 1, b), fill=color, width=width)
        draw.line((l, b - 1, r - 1, b - 1), fill=color, width=width)
    else:
        draw.rectangle(box, outline=color, width=width)


def _piece_image(src: Image.Image, piece: PhotoPiece, idea: CoverIdea) -> Image.Image:
    zoomed = zoom_focus_crop(src, 1.0 + 0.6 * piece.zoom, piece.fx, piece.fy)
    treated = treat(zoomed, piece.tone, idea.red, piece.strength)
    cropped = cover_crop_into(treated, piece.box)
    if piece.shape == "rect":
        return cropped
    out = cropped.convert("RGBA")
    out.putalpha(_shape_mask(cropped.size, piece.shape))
    return out


def _draw_ornament(draw: ImageDraw.ImageDraw, layout: IdeaLayout, idea: CoverIdea) -> None:
    kind = layout.ornament
    color = layout.ornament_color
    if kind == "none":
        return
    box = layout.ornament_box
    if kind == "corner-ticks":
        l, t, r, b = box
        s = max(12, (r - l) // 14)
        for (x, y, dx, dy) in ((l, t, 1, 1), (r, t, -1, 1), (l, b, 1, -1), (r, b, -1, -1)):
            draw.line((x, y, x + dx * s, y), fill=color, width=2)
            draw.line((x, y, x, y + dy * s), fill=color, width=2)
    elif kind == "double-rule":
        base = layout.rules[0][0] if layout.rules else (CANVAS_W // 2 - 80, layout.name.box[3] + 22, CANVAS_W // 2 + 80, layout.name.box[3] + 25)
        thickness = base[3] - base[1]
        y = base[1] + thickness + 10 + int(round(idea.ornament_shift * 24))
        draw.rectangle((base[0], y, base[2], y + 1), fill=color)
    elif kind == "diamond":
        cx, cy = CANVAS_W // 2, (box[1] + box[3]) // 2
        d = max(6, int(round(_lerp(6, 14, idea.ornament_size))))
        draw.polygon([(cx, cy - d), (cx + d, cy), (cx, cy + d), (cx - d, cy)], fill=idea.rule_rgb() if color != PAPER else PAPER)
    elif kind == "second-plate":
        draw.rectangle(box, outline=_mix(HAIRLINE, PAPER, 0.35), width=1)
    elif kind == "stamp":
        l, t, r, b = box
        draw.ellipse(box, outline=color, width=3)
        inset = 10
        draw.ellipse((l + inset, t + inset, r - inset, b - inset), outline=color, width=1)
        cx, cy = (l + r) // 2, (t + b) // 2
        draw.ellipse((cx - 5, cy - 5, cx + 5, cy + 5), fill=color)


def _draw_name(canvas: Image.Image, spec: NameSpec) -> None:
    font = _load_font(spec.size)
    if spec.rotation == 0:
        draw = ImageDraw.Draw(canvas)
        for line, (x, baseline) in zip(spec.lines, spec.anchors):
            draw.text((x, baseline), line, font=font, fill=spec.color, anchor=spec.anchor_mode)
        return
    # vertical: the name is drawn on a transparent sheet (text length x stack height), rotated 90°
    # counter-clockwise (reads bottom-to-top) and pasted into the column box; anchors are sheet coordinates.
    l, t, r, b = spec.rotation_box or spec.box
    text_len, stack_h = max(1, b - t), max(1, r - l)
    sheet = Image.new("RGBA", (text_len, stack_h), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(sheet)
    for line, (x, baseline) in zip(spec.lines, spec.anchors):
        sdraw.text((x, baseline), line, font=font, fill=spec.color + (255,), anchor=spec.anchor_mode)
    rotated = sheet.rotate(90, expand=True)         # -> (stack_h wide, text_len tall)
    canvas.paste(rotated, (l, t), rotated)


def render_idea_cover(photo: Image.Image | Path | str | None, name: str, out_path: Path | str,
                     idea: CoverIdea, layout: IdeaLayout | None = None) -> dict[str, Any]:
    """Render the 1080x1920 poster for one continuous idea: paper, RED real image, thin frame, big name."""
    name = re.sub(r"\s+", " ", str(name or "")).strip().upper()
    layout = layout or compute_idea_layout(idea, name)
    canvas = _paper(CANVAS_W, CANVAS_H, seed=abs(hash(idea.seed)) % 9973)
    draw = ImageDraw.Draw(canvas)

    if photo is not None:
        with (Image.open(photo) if not isinstance(photo, Image.Image) else photo) as src:
            for piece in layout.pieces:
                image = _piece_image(src, piece, idea)
                canvas.paste(image, (piece.box[0], piece.box[1]), image if image.mode == "RGBA" else None)
    draw = ImageDraw.Draw(canvas)
    for box, color in layout.fills:
        draw.rectangle(box, fill=color)
    for box, color, shape in layout.plates:
        _shape_outline(draw, box, shape, color, 2)
    draw.rectangle(layout.frame, outline=layout.frame_color, width=layout.frame_width)
    for box, color in layout.rules:
        draw.rectangle(box, fill=color)
    _draw_ornament(draw, layout, idea)
    _draw_name(canvas, layout.name)

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)
    return {
        "cover_path": str(out_path), "name": name, "name_lines": list(layout.name.lines),
        "name_size": layout.name.size, "tone": idea.tone(), "canvas": [CANVAS_W, CANVAS_H],
        "family": layout.family, "idea": idea.as_dict(), "ornament": layout.ornament,
        "pieces": [{"box": list(p.box), "tone": p.tone, "shape": p.shape} for p in layout.pieces],
        "layout": {"name_box": list(layout.name.box), "photo": list(layout.pieces[0].box),
                   "rules": [list(r[0]) for r in layout.rules], "frame": list(layout.frame)},
        "cover_sha256": _sha256(out_path),
    }


# --- Official YouTube thumbnail: the SAME idea rendered on the 1280x720 spec -----------------
YT_W, YT_H = 1280, 720


def render_landscape_cover(photo: Image.Image | Path | str | None, name: str, out_path: Path | str,
                          idea: CoverIdea) -> dict[str, Any]:
    """1280x720 (YouTube's official custom-thumbnail spec) from the same continuous idea: paper, the RED
    treated image on the right with its offset plate, the big name on the left, one hairline frame."""
    name = re.sub(r"\s+", " ", str(name or "")).strip().upper()
    margin = int(round(_lerp(40, 72, idea.margin_x)))
    name_w = int(round(YT_W * 0.50))
    lines, size, font = fit_name(name, idea, name_w - margin, max_lines=3, scale_floor=0.80)
    name_h, step, cap_h = _name_block_height(lines, font)
    if name_h > YT_H - 2 * margin - 80:
        raise ValueError("the name does not fit the 16:9 thumbnail")

    canvas = _paper(YT_W, YT_H, seed=abs(hash(idea.seed)) % 9973 + 7)
    draw = ImageDraw.Draw(canvas)
    photo_box = (YT_W - margin - 560, margin, YT_W - margin, YT_H - margin)          # 560 x (720 - 2*margin)
    if photo is not None:
        with (Image.open(photo) if not isinstance(photo, Image.Image) else photo) as src:
            treated = treat(zoom_focus_crop(src, 1.0 + 0.6 * idea.zoom, idea.focus_x, idea.focus_y), idea.tone(), idea.red, idea.tone_strength)
        canvas.paste(cover_crop_into(treated, photo_box), (photo_box[0], photo_box[1]))
    draw = ImageDraw.Draw(canvas)
    dx, dy = int(round(idea.plate_dx * 22)), int(round(idea.plate_dy * 22))
    if idea.plate > 0.35:
        draw.rectangle((photo_box[0] + dx, photo_box[1] + dy, photo_box[2] + dx, photo_box[3] + dy), outline=idea.red_rgb(), width=2)
    inset = int(round(_lerp(24, 48, idea.frame_inset)))
    draw.rectangle((inset, inset, YT_W - inset, YT_H - inset), outline=idea.frame_rgb(), width=int(round(_lerp(1, 3, idea.frame_thick))))

    left = margin + 24
    name_top = (YT_H - name_h) // 2 - (20 if idea.rule > 0.45 else 0)
    for index, line in enumerate(lines):
        baseline = name_top + cap_h + index * step
        if idea.align >= 0.999:
            draw.text((left + (name_w - margin) / 2.0, baseline), line, font=font, fill=idea.name_rgb(), anchor="ms")
        else:
            width = float(font.getlength(line))
            x = _lerp(float(left), left + (name_w - margin) - width, idea.align)
            draw.text((x, baseline), line, font=font, fill=idea.name_rgb(), anchor="ls")
    if idea.rule > 0.45:
        length = int(round(_lerp(120, 340, idea.rule_len)))
        thick = max(1, int(round(_lerp(1, 6, idea.rule_thick))))
        cx = left + (name_w - margin) // 2
        y = name_top + name_h + 24
        draw.rectangle((cx - length // 2, y, cx + length // 2, y + thick), fill=idea.rule_rgb())
    if idea.ornament_kind() == "diamond":
        cx = left + (name_w - margin) // 2
        cy = name_top + name_h + 24 + (thick if idea.rule > 0.45 else 0) + 26
        d = max(5, int(round(_lerp(5, 11, idea.ornament_size))))
        draw.polygon([(cx, cy - d), (cx + d, cy), (cx, cy + d), (cx - d, cy)], fill=idea.rule_rgb())

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, "JPEG", quality=92)
    return {
        "cover_path": str(out_path), "name": name, "name_lines": list(lines), "name_size": size,
        "tone": idea.tone(), "canvas": [YT_W, YT_H], "family": "landscape-16x9", "idea": idea.as_dict(),
        "spec": "YouTube custom thumbnail 1280x720 JPEG < 2 MB", "cover_sha256": _sha256(out_path),
    }


def _sha256(path: Path | str) -> str:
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

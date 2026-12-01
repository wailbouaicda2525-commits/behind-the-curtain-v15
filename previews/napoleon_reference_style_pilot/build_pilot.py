#!/usr/bin/env python3
"""Build a 2–4 minute reference-style kommunalka pilot, never publish it.

The edit has two timing layers: a coherent visual anchor and short, measured
narration phrases that add information over that anchor. Each narration phrase
is synthesized separately, decoded to PCM and placed at an exact sample offset.
The same offset drives its caption and visual micro-edit.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import statistics
import subprocess
import sys
import wave

import cv2
import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from voice_engine_v15 import mix_cinema_audio_v15, synthesize_voice_v15  # noqa: E402
from v41_napoleon_runtime import conform_audio_to_wav, require_safe_tempo  # noqa: E402

HERE = Path(__file__).resolve().parent
ASSETS = HERE / "assets"
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
FFPROBE = os.environ.get("FFPROBE", "ffprobe")
W, H, FPS, SR = 1920, 1080, 24, 48000
IVORY = (240, 236, 226)
PAPER = (218, 210, 193)
MUTED = (157, 157, 151)
YELLOW = (216, 183, 103)
RED = (151, 46, 38)
INK = (20, 21, 21)
FONT_DISPLAY = ROOT / "fonts" / "Montserrat-Black.ttf"
FONT_BOLD = ROOT / "fonts" / "Montserrat-Bold.ttf"
FONT_BODY = ROOT / "fonts" / "SpaceGrotesk-Var.ttf"
FONT_MONO = Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf")

NARRATION_SHA256 = "ff8ccbca4a08686eb2d1a319df80c294228cf6b3030ddf498ab680cf142ba9c0"
COMMONS_FILE = "https://commons.wikimedia.org/wiki/Special:Redirect/file/"
HAMMOND_CREDIT = "Thomas Taylor Hammond / University of Virginia CREEES"
SOURCES = {
    "corridor": {
        "path": str(ASSETS / "corridor.jpg"),
        "label": "KOMMUNALKA / MODERN MUSEUM VIEW",
        "credit": "Kommunalka1912 / Wikimedia Commons",
        "license": "CC BY-SA 4.0",
        "url": "https://commons.wikimedia.org/wiki/File:Dovlatov_Museum-Apartment_(Saint_Petersburg)_-_communal_corridor.jpg",
        "original_url": COMMONS_FILE + "Dovlatov_Museum-Apartment_%28Saint_Petersburg%29_-_communal_corridor.jpg",
        "period_status": "Communal flat 34, Rubinstein Street 23; modern museum documentation, not a period photograph",
        "context_class": "Kommunalka — museum documentation",
    },
    "room": {
        "path": str(ASSETS / "room.jpg"),
        "label": "KOMMUNALKA / DOVLATOV'S ROOM / MODERN MUSEUM VIEW",
        "credit": "Kommunalka1912 / Wikimedia Commons",
        "license": "CC BY-SA 4.0",
        "url": "https://commons.wikimedia.org/wiki/File:Dovlatov_Museum-Apartment_(Saint_Petersburg)_-_Dovlatov%27s_room.jpg",
        "original_url": COMMONS_FILE + "Dovlatov_Museum-Apartment_%28Saint_Petersburg%29_-_Dovlatov%27s_room.jpg",
        "period_status": "Dovlatov's room in communal flat 34; modern museum documentation, not a period photograph",
        "context_class": "Kommunalka — museum documentation",
    },
    "cat_window": {
        "path": str(ASSETS / "communal_flat_window_2015.jpg"),
        "label": "KOMMUNALKA INTERIOR / 2015 / NOT A PERIOD PHOTOGRAPH",
        "credit": "Alexey Komarov / Wikimedia Commons",
        "license": "CC BY-SA 4.0",
        "url": "https://commons.wikimedia.org/wiki/File:A_cat_in_communal_flat_in_Saint_Petersburg.jpg",
        "original_url": COMMONS_FILE + "A_cat_in_communal_flat_in_Saint_Petersburg.jpg",
        "period_status": "Cat at a window in a Saint Petersburg communal flat, photographed in 2015",
        "context_class": "Kommunalka — modern interior",
    },
    "syro_stairs": {
        "path": str(ASSETS / "communal_house_stairs_2005.jpg"),
        "label": "COMMUNAL HOUSE + DORMITORY / 2005 / NOT A KOMMUNALKA",
        "credit": "NVO / Wikimedia Commons",
        "license": "CC BY-SA 3.0",
        "url": "https://commons.wikimedia.org/wiki/File:Moscow,_4th_Syromyatnichesky_3-5_inside_2005.jpg",
        "original_url": COMMONS_FILE + "Moscow%2C_4th_Syromyatnichesky_3-5_inside_2005.jpg",
        "period_status": "1930 constructivist communal house; stairs photographed in 2005, with a police dormitory on this floor; not a subdivided kommunalka",
        "context_class": "Communal house and dormitory — not a kommunalka",
    },
    "salamatinykh": {
        "path": str(ASSETS / "salamatinykh_kommunalka_building_2014.jpg"),
        "label": "KOMMUNALKA BUILDING / MEDYN / 2014",
        "credit": "Tohanet / Wikimedia Commons",
        "license": "CC BY-SA 3.0",
        "url": "https://commons.wikimedia.org/wiki/File:%D0%A3%D1%81%D0%B0%D0%B4%D1%8C%D0%B1%D0%B0_%D0%A1%D0%B0%D0%BB%D0%B0%D0%BC%D0%B0%D1%82%D0%B8%D0%BD%D1%8B%D1%85.JPG",
        "original_url": COMMONS_FILE + "%D0%A3%D1%81%D0%B0%D0%B4%D1%8C%D0%B1%D0%B0_%D0%A1%D0%B0%D0%BB%D0%B0%D0%BC%D0%B0%D1%82%D0%B8%D0%BD%D1%8B%D1%85.JPG",
        "period_status": "Salamatinykh manor in Medyn, documented by the source as converted into several kommunalkas; photographed in 2014",
        "context_class": "Kommunalka building — modern exterior",
    },
    "dorm_group": {
        "path": str(ASSETS / "msu_dormitory_students_1964.jpg"),
        "label": "DORMITORY CONTEXT / MSU / PROBABLY 1964 / NOT A KOMMUNALKA",
        "credit": HAMMOND_CREDIT,
        "license": "CC BY-SA 4.0",
        "url": "https://commons.wikimedia.org/wiki/File:Students_in_a_Dorm_Moscow_1964.jpg",
        "original_url": COMMONS_FILE + "Students_in_a_Dorm_Moscow_1964.jpg",
        "period_status": "Students in a Moscow dormitory, probably in 1964; source identification is probable, not certain",
        "context_class": "Dormitory — not a kommunalka",
    },
    "dorm_work": {
        "path": str(ASSETS / "msu_dormitory_work_1964.jpg"),
        "label": "DORMITORY CONTEXT / MSU / 1964 / NOT A KOMMUNALKA",
        "credit": HAMMOND_CREDIT,
        "license": "CC BY-SA 4.0",
        "url": "https://commons.wikimedia.org/wiki/File:Hammond_Collection_Moscow_Unlabeled_48._Hammond_in_his_MSU_room.jpg",
        "original_url": COMMONS_FILE + "Hammond_Collection_Moscow_Unlabeled_48._Hammond_in_his_MSU_room.jpg",
        "period_status": "Thomas Hammond working in his Moscow State University dormitory room in 1964; explicitly not a home",
        "context_class": "Dormitory — not a kommunalka",
    },
    "shared_kitchen": {
        "path": str(ASSETS / "dzhalil_communal_kitchen.jpg"),
        "label": "SHARED KITCHEN / MUSEUM RECONSTRUCTION / NOT A PERIOD PHOTOGRAPH",
        "credit": "Engelberthumperdink / Wikimedia Commons",
        "license": "CC BY-SA 4.0",
        "url": "https://commons.wikimedia.org/wiki/File:%D0%A1ommunal_kitchen,_Dzhalil_museum_apartment_(2021-05-18)_07.jpg",
        "original_url": COMMONS_FILE + "%D0%A1ommunal_kitchen%2C_Dzhalil_museum_apartment_%282021-05-18%29_07.jpg",
        "period_status": "Communal kitchen with stove in the Musa Dzhalil museum apartment, Kazan; furnished from family memories and photographed in 2021 — a reconstruction, not a period photograph",
        "context_class": "Kommunalka — museum reconstruction",
    },
    "dorogomilovo": {
        "path": str(ASSETS / "dorogomilovo_housing_1958.jpg"),
        "label": "HOUSING CONTEXT / DOROGOMILOVO, MOSCOW / 1958",
        "credit": HAMMOND_CREDIT,
        "license": "CC BY-SA 4.0",
        "url": "https://commons.wikimedia.org/wiki/File:Hammond_Slides_Moscow_169._Dorogomilovo.jpg",
        "original_url": COMMONS_FILE + "Hammond_Slides_Moscow_169._Dorogomilovo.jpg",
        "period_status": "Old Dorogomilovo buildings and construction photographed in 1958; housing context, not a kommunalka interior",
        "context_class": "Housing context — not a kommunalka",
    },
    "leninsky": {
        "path": str(ASSETS / "leninsky_prospekt.jpg"),
        "label": "HOUSING CONTEXT / LENINSKY PROSPECT, MOSCOW / 1958",
        "credit": HAMMOND_CREDIT,
        "license": "CC BY-SA 4.0",
        "url": "https://commons.wikimedia.org/wiki/File:Hammond_Slides_Moscow_181._Leninsky_Prospect.jpg",
        "original_url": COMMONS_FILE + "Hammond_Slides_Moscow_181._Leninsky_Prospect.jpg",
        "period_status": "Leninsky Prospect construction in 1958; source identifies buildings completed in 1956",
        "context_class": "Housing context — not a kommunalka",
    },
    "central_asia_housing": {
        "path": str(ASSETS / "central_asia_housing_1964.jpg"),
        "label": "HOUSING CONTEXT / SOVIET CENTRAL ASIA / 1964",
        "credit": HAMMOND_CREDIT,
        "license": "CC BY-SA 4.0",
        "url": "https://commons.wikimedia.org/wiki/File:Hammond_Slides_Central_Asia_Unlabeled_42.jpg",
        "original_url": COMMONS_FILE + "Hammond_Slides_Central_Asia_Unlabeled_42.jpg",
        "period_status": "Soviet housing in Central Asia in 1964; exact location and people are unidentified in the source",
        "context_class": "Housing context — not a kommunalka",
    },
    "vilnius_reconstruction": {
        "path": str(ASSETS / "vilnius_flat_reconstruction.jpg"),
        "label": "MUSEUM RECONSTRUCTION / 1960s FLAT / NOT A KOMMUNALKA",
        "credit": "Хомелка / Wikimedia Commons",
        "license": "CC BY-SA 3.0",
        "url": "https://commons.wikimedia.org/wiki/File:Vilnius_Energy_and_Technology_Museum_48.JPG",
        "original_url": COMMONS_FILE + "Vilnius_Energy_and_Technology_Museum_48.JPG",
        "period_status": "Museum reconstruction of a typical 1960s Soviet prefabricated apartment, photographed in Vilnius in 2013; not a kommunalka",
        "context_class": "Museum reconstruction — not a kommunalka",
    },
    "new_arbat": {
        "path": str(ASSETS / "new_arbat_housing_1972.jpg"),
        "label": "HOUSING CONTEXT / NEW ARBAT, MOSCOW / 1972",
        "credit": HAMMOND_CREDIT,
        "license": "CC BY-SA 4.0",
        "url": "https://commons.wikimedia.org/wiki/File:Hammond_Slides_Moscow_26.jpg",
        "original_url": COMMONS_FILE + "Hammond_Slides_Moscow_26.jpg",
        "period_status": "Aerial view along New Arbat from the Ukraina Hotel in 1972; housing context only",
        "context_class": "Housing context — not a kommunalka",
    },
    "kiev_construction": {
        "path": str(ASSETS / "kiev_construction_1975.jpg"),
        "label": "HOUSING CONTEXT / KIEV / 1975",
        "credit": HAMMOND_CREDIT,
        "license": "CC BY-SA 4.0",
        "url": "https://commons.wikimedia.org/wiki/File:Hammond_Slides_Kiev_03.jpg",
        "original_url": COMMONS_FILE + "Hammond_Slides_Kiev_03.jpg",
        "period_status": "Street view of a construction zone in Kiev in 1975; housing context only",
        "context_class": "Housing context — not a kommunalka",
    },
    "worker_family": {
        "path": str(ASSETS / "worker_family_standard_flat_1976.jpg"),
        "label": "STANDARD APARTMENT / KIEV / 1976 / NOT A KOMMUNALKA",
        "credit": "Boris Kavashkin / RIA Novosti archive, image #77629",
        "license": "CC BY-SA 3.0",
        "url": "https://commons.wikimedia.org/wiki/File:RIAN_archive_77629_Worker%27s_family.jpg",
        "original_url": COMMONS_FILE + "RIAN_archive_77629_Worker%27s_family.jpg",
        "period_status": "Worker's family in a standard apartment in Kiev in 1976; separate-flat context, not an identified kommunalka",
        "context_class": "Standard apartment — not a kommunalka",
    },
}


def font(path: Path, size: int) -> ImageFont.FreeTypeFont:
    for candidate in (path, FONT_BODY, Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")):
        if candidate.exists():
            return ImageFont.truetype(str(candidate), int(size))
    return ImageFont.load_default()


def clean(text: object) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def wrap(draw: ImageDraw.ImageDraw, text: str, face: ImageFont.FreeTypeFont, width: int) -> list[str]:
    words = clean(text).split()
    if not words:
        return []
    lines, line = [], words[0]
    for word in words[1:]:
        candidate = f"{line} {word}"
        if draw.textlength(candidate, font=face) <= width:
            line = candidate
        else:
            lines.append(line)
            line = word
    lines.append(line)
    return lines


def fit(text: str, path: Path, maximum: int, minimum: int, width: int, max_lines: int = 2):
    probe = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    for size in range(maximum, minimum - 1, -2):
        face = font(path, size)
        lines = wrap(probe, text, face, width)
        if len(lines) <= max_lines:
            return face, lines
    return font(path, minimum), wrap(probe, text, font(path, minimum), width)[:max_lines]


def smooth(value: float) -> float:
    x = max(0.0, min(1.0, value))
    return x * x * (3.0 - 2.0 * x)


def bgr(rgb: tuple[int, int, int]) -> tuple[int, int, int]:
    return rgb[2], rgb[1], rgb[0]


def to_bgra(image: Image.Image) -> np.ndarray:
    return cv2.cvtColor(np.asarray(image.convert("RGBA")), cv2.COLOR_RGBA2BGRA)


def alpha_comp(frame: np.ndarray, overlay: np.ndarray, opacity: float = 1.0) -> np.ndarray:
    if overlay is None or opacity <= 0.001:
        return frame
    ov = overlay.copy()
    if opacity < 0.999:
        ov[:, :, 3] = np.clip(ov[:, :, 3].astype(np.float32) * opacity, 0, 255).astype(np.uint8)
    alpha = ov[:, :, 3:4].astype(np.float32) / 255.0
    return np.clip(ov[:, :, :3] * alpha + frame.astype(np.float32) * (1.0 - alpha), 0, 255).astype(np.uint8)


def cover(image: np.ndarray, width: int, height: int) -> np.ndarray:
    ih, iw = image.shape[:2]
    scale = max(width / iw, height / ih)
    resized = cv2.resize(image, (math.ceil(iw * scale), math.ceil(ih * scale)), interpolation=cv2.INTER_CUBIC)
    x = max(0, (resized.shape[1] - width) // 2)
    y = max(0, (resized.shape[0] - height) // 2)
    return resized[y:y + height, x:x + width].copy()


def grade(image: np.ndarray) -> np.ndarray:
    arr = image.astype(np.float32)
    luma = arr[:, :, 0] * 0.114 + arr[:, :, 1] * 0.587 + arr[:, :, 2] * 0.299
    arr = arr * 0.24 + luma[:, :, None] * 0.76
    arr = (arr - 120.0) * 1.04 + 120.0
    arr[:, :, 0] *= 0.91
    arr[:, :, 1] *= 0.98
    arr[:, :, 2] *= 1.06
    return np.clip(arr, 0, 255).astype(np.uint8)


def textured_canvas() -> np.ndarray:
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    base = np.zeros((H, W, 3), dtype=np.float32)
    base[:, :, 0] = 21 + 4 * (1 - yy / H) + 2 * xx / W
    base[:, :, 1] = 19 + 3 * (1 - yy / H)
    base[:, :, 2] = 17 + 2 * (1 - yy / H)
    rng = np.random.default_rng(1917)
    grain = rng.normal(0, 1.0, (H // 4, W // 4)).astype(np.float32)
    grain = cv2.resize(grain, (W, H), interpolation=cv2.INTER_LINEAR)
    return np.clip(base + grain[:, :, None], 0, 255).astype(np.uint8)


class PilotRenderer:
    def __init__(self, timeline: list[dict]):
        self.timeline = timeline
        # Build plates one at a time: retaining fifteen 8–10K originals would
        # waste more than a gigabyte without improving the rendered picture.
        self.large_photos: dict[str, np.ndarray] = {}
        for key, row in SOURCES.items():
            image = cv2.imread(row["path"])
            if image is None:
                raise RuntimeError(f"Missing or unreadable source image: {key} / {row['path']}")
            self.large_photos[key] = self._photo_plate(image)
        self.base_cache: dict[int, np.ndarray] = {}
        self.overlay_cache: dict[int, np.ndarray] = {}
        self.subtitle_cache: dict[int, np.ndarray] = {}
        self.vignette = self._vignette()

    @staticmethod
    def _vignette() -> np.ndarray:
        sy, sx = np.mgrid[-1:1:270j, -1:1:480j].astype(np.float32)
        radius = np.sqrt((sx * 0.82) ** 2 + sy**2)
        mask = 1.0 - 0.22 * np.clip((radius - 0.32) / 0.92, 0, 1) ** 1.5
        return cv2.resize(mask, (W, H), interpolation=cv2.INTER_LINEAR)[:, :, None]

    @staticmethod
    def _photo_plate(image: np.ndarray) -> np.ndarray:
        pw, ph = 2200, 1238
        background = cover(image, pw, ph)
        background = cv2.GaussianBlur(background, (0, 0), 28)
        background = np.clip(background.astype(np.float32) * 0.43, 0, 255).astype(np.uint8)
        ih, iw = image.shape[:2]
        scale = min(pw / iw, 1030 / ih)
        fw, fh = int(iw * scale), int(ih * scale)
        foreground = cv2.resize(image, (fw, fh), interpolation=cv2.INTER_CUBIC)
        x, y = (pw - fw) // 2, 74
        if y + fh > ph:
            y = max(0, ph - fh - 40)
        background[y:y + fh, x:x + fw] = foreground
        return grade(background)

    def _photo(self, key: str, progress: float, index: int) -> np.ndarray:
        plate = self.large_photos[key]
        p = smooth(progress)
        crop_w = int(W * (1.055 - 0.055 * p))
        crop_h = int(H * (1.055 - 0.055 * p))
        direction = -1 if index % 2 else 1
        cx = plate.shape[1] / 2 + direction * (p - 0.5) * 52
        cy = plate.shape[0] / 2 + (0.5 - p) * 20
        x0 = int(max(0, min(plate.shape[1] - crop_w, cx - crop_w / 2)))
        y0 = int(max(0, min(plate.shape[0] - crop_h, cy - crop_h / 2)))
        crop = plate[y0:y0 + crop_h, x0:x0 + crop_w]
        return cv2.resize(crop, (W, H), interpolation=cv2.INTER_LINEAR)

    @staticmethod
    def _draw_plan(draw: ImageDraw.ImageDraw, kitchen: bool = False) -> None:
        # Original explanatory graphic, deliberately not presented as an archival plan.
        x0, y0, x1, y1 = 275, 205, 1645, 795
        draw.rounded_rectangle((x0, y0, x1, y1), radius=8, fill=(51, 49, 44), outline=(151, 139, 115), width=3)
        corridor = (x0 + 60, 455, x1 - 60, 585)
        draw.rectangle(corridor, fill=(105, 82, 55), outline=YELLOW, width=3)
        rooms = [
            (x0 + 65, y0 + 55, x0 + 415, 435, "ROOM A", "PRIVATE"),
            (x0 + 465, y0 + 55, x0 + 815, 435, "ROOM B", "PRIVATE"),
            (x0 + 865, y0 + 55, x0 + 1215, 435, "ROOM C", "PRIVATE"),
        ]
        for rx0, ry0, rx1, ry1, title, status in rooms:
            draw.rectangle((rx0, ry0, rx1, ry1), fill=(75, 72, 63), outline=PAPER, width=2)
            draw.text(((rx0 + rx1) / 2, ry0 + 68), title, font=font(FONT_BOLD, 34), fill=IVORY, anchor="mm")
            draw.text(((rx0 + rx1) / 2, ry0 + 122), status, font=font(FONT_MONO, 22), fill=MUTED, anchor="mm")
        shared = [
            (x0 + 65, 605, x0 + 515, y1 - 45, "KITCHEN", "SHARED"),
            (x0 + 565, 605, x0 + 865, y1 - 45, "TOILET", "SHARED"),
            (x0 + 915, 605, x0 + 1215, y1 - 45, "BATHROOM", "SHARED"),
        ]
        for rx0, ry0, rx1, ry1, title, status in shared:
            active = kitchen and title == "KITCHEN"
            draw.rectangle((rx0, ry0, rx1, ry1), fill=(117, 75, 45) if active else (83, 66, 49), outline=YELLOW if active else (186, 158, 105), width=4 if active else 2)
            draw.text(((rx0 + rx1) / 2, ry0 + 52), title, font=font(FONT_BOLD, 29), fill=IVORY, anchor="mm")
            draw.text(((rx0 + rx1) / 2, ry0 + 98), status, font=font(FONT_MONO, 21), fill=YELLOW, anchor="mm")
        draw.text((960, 520), "SHARED CORRIDOR", font=font(FONT_BOLD, 32), fill=IVORY, anchor="mm")
        draw.text((960, 835), "ORIGINAL EXPLANATORY GRAPHIC / NOT AN ARCHIVAL FLOOR PLAN", font=font(FONT_MONO, 18), fill=MUTED, anchor="mm")

    def _vector_base(self, row: dict) -> np.ndarray:
        treatment = row["treatment"]
        image = Image.fromarray(cv2.cvtColor(textured_canvas(), cv2.COLOR_BGR2RGB)).convert("RGBA")
        draw = ImageDraw.Draw(image)
        if treatment == "plan":
            self._draw_plan(draw, kitchen=row["anchor"] == "plan_kitchen")
        elif treatment == "card":
            draw.rounded_rectangle((265, 175, 1655, 835), radius=8, fill=(224, 216, 197), outline=(242, 233, 213), width=2)
            draw.rectangle((265, 175, 1655, 262), fill=RED)
            draw.text((315, 202), "KOMMUNALKA / SHARED LIVES", font=font(FONT_MONO, 25), fill=IVORY)
            details = row.get("details") or []
            for idx, detail in enumerate(details):
                y = 560 + idx * 61
                draw.rectangle((380, y + 3, 405, y + 28), outline=RED, width=3)
                draw.line((384, y + 15, 393, y + 24, 409, y - 2), fill=RED, width=4)
                draw.text((440, y), detail, font=font(FONT_BOLD, 30), fill=(54, 50, 43))
            draw.text((315, 790), "NO INVENTED QUOTATION / GENERAL EXPERIENCES VARIED", font=font(FONT_MONO, 18), fill=(102, 90, 73))
        elif treatment == "compare":
            panels = [(150, 220, 905, 805, "KOMMUNALKA"), (1015, 220, 1770, 805, "SEPARATE FLAT")]
            for x0, y0, x1, y1, title in panels:
                draw.rounded_rectangle((x0, y0, x1, y1), radius=8, fill=(47, 45, 40), outline=(149, 135, 111), width=2)
                draw.text(((x0 + x1) / 2, y0 + 54), title, font=font(FONT_BOLD, 33), fill=IVORY, anchor="mm")
            # Shared plan: three households around one common core.
            for idx, label in enumerate(("A", "B", "C")):
                x = 205 + idx * 205
                draw.rectangle((x, 340, x + 170, 475), fill=(78, 74, 65), outline=PAPER, width=2)
                draw.text((x + 85, 407), f"ROOM {label}", font=font(FONT_BOLD, 23), fill=IVORY, anchor="mm")
            draw.rectangle((205, 535, 790, 690), fill=(112, 76, 48), outline=YELLOW, width=3)
            draw.text((498, 595), "SHARED", font=font(FONT_BOLD, 34), fill=IVORY, anchor="mm")
            draw.text((498, 646), "KITCHEN + TOILET", font=font(FONT_MONO, 22), fill=YELLOW, anchor="mm")
            # Self-contained flat: one household contains its own facilities.
            draw.rectangle((1080, 340, 1705, 690), fill=(70, 69, 61), outline=PAPER, width=3)
            draw.text((1392, 410), "ONE HOUSEHOLD", font=font(FONT_BOLD, 31), fill=IVORY, anchor="mm")
            draw.rectangle((1130, 500, 1375, 625), outline=YELLOW, width=3)
            draw.rectangle((1410, 500, 1655, 625), outline=YELLOW, width=3)
            draw.text((1252, 562), "KITCHEN", font=font(FONT_BOLD, 24), fill=IVORY, anchor="mm")
            draw.text((1532, 562), "TOILET", font=font(FONT_BOLD, 24), fill=IVORY, anchor="mm")
            draw.text((960, 845), "ORIGINAL EXPLANATORY GRAPHIC / SPATIAL RELATIONSHIPS, NOT TO SCALE", font=font(FONT_MONO, 18), fill=MUTED, anchor="mm")
        elif treatment == "timeline":
            draw.line((260, 570, 1660, 570), fill=(164, 143, 102), width=5)
            events = [(340, "1953", "A NEW PROMISE"), (820, "1950s–60s", "MASS CONSTRUCTION"), (1500, "LATER", "OLD FLATS REMAIN")]
            for x, year, label in events:
                draw.ellipse((x - 15, 555, x + 15, 585), fill=YELLOW)
                draw.text((x, 485), year, font=font(FONT_BOLD, 39), fill=IVORY, anchor="mm")
                draw.text((x, 640), label, font=font(FONT_MONO, 23), fill=YELLOW, anchor="mm")
            draw.text((960, 785), "CONSTRUCTION TOOK YEARS / THE TRANSITION OVERLAPPED", font=font(FONT_MONO, 23), fill=MUTED, anchor="mm")
        return cv2.cvtColor(np.asarray(image.convert("RGB")), cv2.COLOR_RGB2BGR)

    def base(self, index: int, progress: float) -> np.ndarray:
        row = self.timeline[index]
        if row["treatment"] in {"image", "chapter"}:
            frame = self._photo(row["anchor"], progress, index)
        else:
            if index not in self.base_cache:
                self.base_cache[index] = self._vector_base(row)
            frame = self.base_cache[index].copy()
        # A subtle lower gradient protects emphasis text and subtitles.
        y = np.arange(H, dtype=np.float32)
        lower = np.clip((y - 430.0) / 470.0, 0.0, 1.0)
        lower = lower * lower * (3.0 - 2.0 * lower)
        gradient = (1.0 - 0.47 * lower).reshape(H, 1, 1)
        chapter_dim = 0.57 if row["treatment"] == "chapter" else 1.0
        frame = np.clip(frame.astype(np.float32) * gradient * self.vignette * chapter_dim, 0, 255).astype(np.uint8)
        return frame

    def overlay(self, index: int) -> np.ndarray:
        if index in self.overlay_cache:
            return self.overlay_cache[index]
        row = self.timeline[index]
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        # Persistent provenance and chapter labels are deliberately small.
        draw.text((62, 42), "BEHIND THE CURTAIN  /  KOMMUNALKA", font=font(FONT_MONO, 20), fill=IVORY + (225,))
        chapter = int(row["chapter"])
        chapter_text = "OPENING" if chapter == 0 else f"CHAPTER {chapter:02d} / 02"
        draw.text((W - 62, 42), chapter_text, font=font(FONT_MONO, 20), fill=YELLOW + (235,), anchor="ra")
        if row["anchor"] in SOURCES:
            draw.text((62, 91), SOURCES[row["anchor"]]["label"], font=font(FONT_MONO, 17), fill=MUTED + (235,))
        elif row["treatment"] in {"plan", "compare", "timeline"}:
            draw.text((62, 91), "ORIGINAL EXPLANATORY GRAPHIC", font=font(FONT_MONO, 17), fill=MUTED + (235,))
        else:
            draw.text((62, 91), "EDITORIAL SUMMARY / NO INVENTED QUOTATION", font=font(FONT_MONO, 17), fill=MUTED + (235,))

        if row["treatment"] == "chapter":
            draw.rectangle((108, 240, 116, 700), fill=RED + (255,))
            draw.text((155, 250), f"CHAPTER {chapter:02d}", font=font(FONT_MONO, 27), fill=YELLOW + (255,))
            face, lines = fit(row["chapter_title"], FONT_DISPLAY, 79, 48, 1450, 3)
            y = 335
            for line in lines:
                draw.text((150, y), line, font=face, fill=IVORY + (255,))
                y += face.size + 15
            draw.text((155, min(690, y + 30)), row["headline"], font=font(FONT_BOLD, 34), fill=YELLOW + (255,))
            draw.text((155, min(742, y + 82)), row["subline"], font=font(FONT_BODY, 27), fill=IVORY + (230,))
        elif row["treatment"] == "card":
            face, lines = fit(row["headline"], FONT_DISPLAY, 66, 40, 1230, 2)
            y = 310
            for line in lines:
                draw.text((960, y), line, font=face, fill=(44, 41, 36, 255), anchor="ma")
                y += face.size + 10
            subface, sublines = fit(row["subline"], FONT_BOLD, 31, 23, 1190, 2)
            for line in sublines:
                draw.text((960, y + 12), line, font=subface, fill=RED + (255,), anchor="ma")
                y += subface.size + 5
        elif row["treatment"] in {"plan", "compare", "timeline"}:
            face, lines = fit(row["headline"], FONT_DISPLAY, 58, 34, 1530, 1)
            draw.text((960, 139), lines[0], font=face, fill=IVORY + (255,), anchor="mm")
            subface, sublines = fit(row["subline"], FONT_BOLD, 25, 19, 1530, 1)
            draw.text((960, 188), sublines[0], font=subface, fill=YELLOW + (255,), anchor="mm")
        else:
            face, lines = fit(row["headline"], FONT_DISPLAY, 78, 43, 1530, 2)
            y = 725 - (len(lines) - 1) * 70
            for line in lines:
                draw.text((960, y), line, font=face, fill=IVORY + (255,), stroke_width=2, stroke_fill=(0, 0, 0, 110), anchor="mm")
                y += face.size + 12
            subface, sublines = fit(row["subline"], FONT_BOLD, 30, 22, 1490, 2)
            for line in sublines:
                draw.text((960, y + 15), line, font=subface, fill=YELLOW + (255,), stroke_width=1, stroke_fill=(0, 0, 0, 120), anchor="mm")
                y += subface.size + 7
        self.overlay_cache[index] = to_bgra(layer)
        return self.overlay_cache[index]

    def subtitle(self, index: int) -> np.ndarray:
        if index in self.subtitle_cache:
            return self.subtitle_cache[index]
        row = self.timeline[index]
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        face = font(FONT_BODY, 35)
        lines = wrap(draw, row["text"], face, 1510)
        if len(lines) > 2:
            face = font(FONT_BODY, 31)
            lines = wrap(draw, row["text"], face, 1580)
        line_h = face.size + 12
        box_h = len(lines) * line_h + 34
        y0 = H - box_h - 34
        draw.rounded_rectangle((130, y0, W - 130, H - 30), radius=14, fill=(0, 0, 0, 153))
        for line_no, line in enumerate(lines):
            draw.text((960, y0 + 18 + line_no * line_h), line, font=face, fill=(250, 248, 242, 255), anchor="ma")
        self.subtitle_cache[index] = to_bgra(layer)
        return self.subtitle_cache[index]

    def frame(self, index: int, local_time: float, duration: float) -> np.ndarray:
        progress = max(0.0, min(1.0, local_time / max(0.001, duration)))
        frame = self.base(index, progress)
        row = self.timeline[index]
        fade = smooth(local_time / 0.42) * smooth((duration - local_time) / 0.22)
        frame = alpha_comp(frame, self.overlay(index), opacity=fade)
        caption_start = row["cue_start"] - row["scene_start"]
        caption_end = row["speech_end"] - row["scene_start"] + 0.08
        if caption_start - 0.05 <= local_time <= caption_end:
            frame = alpha_comp(frame, self.subtitle(index))
        return frame


def decode_mono(path: Path) -> np.ndarray:
    raw = subprocess.check_output([FFMPEG, "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "1", "-ar", str(SR), "pipe:1"])
    return np.frombuffer(raw, dtype=np.float32).copy()


def write_wav(path: Path, samples: np.ndarray) -> None:
    pcm = (np.clip(samples, -1.0, 1.0) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(SR)
        handle.writeframes(pcm.tobytes())


def asset_variety_audit(rows: list[dict]) -> dict:
    """Fail the build if this pilot recycles a photograph or a duplicate file."""
    photographic = [row for row in rows if row["treatment"] in {"image", "chapter"}]
    anchors = [row["anchor"] for row in photographic]
    counts = Counter(anchors)
    repeated = {key: count for key, count in counts.items() if count != 1}
    if repeated:
        raise AssertionError(f"Photographs may appear only once in this pilot: {repeated}")
    if len(photographic) != 15 or len(rows) - len(photographic) != 5:
        raise AssertionError(
            f"Expected 15 single-use photographs plus 5 graphics; got {len(photographic)} and {len(rows) - len(photographic)}"
        )
    if set(anchors) != set(SOURCES):
        raise AssertionError(f"Content/source mismatch: unused={set(SOURCES) - set(anchors)}, unknown={set(anchors) - set(SOURCES)}")

    assets = []
    hashes = {}
    for anchor in anchors:
        path = Path(SOURCES[anchor]["path"])
        if not path.is_file():
            raise AssertionError(f"Missing source asset: {anchor} / {path}")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest in hashes:
            raise AssertionError(f"Different anchors contain the same photograph: {anchor} and {hashes[digest]}")
        hashes[digest] = anchor
        assets.append({"anchor": anchor, "file": path.name, "sha256": digest})
    return {
        "photographic_passages": len(photographic),
        "unique_photographs": len(counts),
        "original_graphics": len(rows) - len(photographic),
        "no_repeated_photograph": True,
        "unique_file_hashes": len(hashes),
        "usage_order": anchors,
        "source_assets": assets,
    }


def write_asset_contact_sheet(out_dir: Path) -> Path:
    """Create a review sheet of the actual full-resolution files before editing."""
    cell_w, cell_h, columns = 640, 285, 3
    rows_n = math.ceil(len(SOURCES) / columns)
    sheet = Image.new("RGB", (cell_w * columns, cell_h * rows_n), (14, 14, 14))
    draw = ImageDraw.Draw(sheet)
    for index, (key, source) in enumerate(SOURCES.items()):
        pixels = cv2.imread(source["path"])
        if pixels is None:
            raise RuntimeError(f"Cannot review missing source: {key}")
        ih, iw = pixels.shape[:2]
        scale = min(620 / iw, 220 / ih)
        thumb = cv2.resize(pixels, (max(1, int(iw * scale)), max(1, int(ih * scale))), interpolation=cv2.INTER_AREA)
        x, y = (index % columns) * cell_w, (index // columns) * cell_h
        px = x + (cell_w - thumb.shape[1]) // 2
        py = y + (220 - thumb.shape[0]) // 2
        rgb = cv2.cvtColor(thumb, cv2.COLOR_BGR2RGB)
        sheet.paste(Image.fromarray(rgb), (px, py))
        draw.text((x + 10, y + 226), f"{index + 1:02d} / {key}", font=font(FONT_BOLD, 18), fill=IVORY)
        draw.text((x + 10, y + 251), source["context_class"], font=font(FONT_MONO, 12), fill=YELLOW)
        draw.text((x + 10, y + 269), source["license"], font=font(FONT_MONO, 11), fill=MUTED)
    output = out_dir / "ASSET_contact_sheet_15_single_use.jpg"
    sheet.save(output, quality=92)
    return output


def validate_content(content: dict) -> None:
    rows = content["segments"]
    assert content.get("target_duration_seconds") == 120.0
    assert 18 <= len(rows) <= 24
    assert {row["chapter"] for row in rows} == {0, 1, 2}
    assert sum(row.get("chapter_title") is not None for row in rows) == 2
    narration_digest = hashlib.sha256("\n".join(row["text"] for row in rows).encode()).hexdigest()
    assert narration_digest == NARRATION_SHA256, "The approved narration text changed unexpectedly"
    for row in rows:
        assert 5 <= len(row["text"].split()) <= 24, row["text"]
        assert row["treatment"] in {"image", "chapter", "plan", "card", "compare", "timeline"}
        assert row["headline"] and row["subline"]
        joined = json.dumps(row).lower()
        assert "amazon" not in joined and "book" not in joined and "midroll" not in joined
        if row["treatment"] in {"image", "chapter"}:
            assert row["anchor"] in SOURCES
    variety = asset_variety_audit(rows)
    print(
        f"Content QA: {len(rows)} measured phrases, {sum(len(r['text'].split()) for r in rows)} words, "
        f"2 chapters, {variety['unique_photographs']} single-use photographs, 5 graphics, no promotion"
    )


def prepare_audio(content: dict, work: Path) -> tuple[list[dict], float, Path, dict]:
    audio_dir = work / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    segments = []
    for index, source_row in enumerate(content["segments"]):
        row = dict(source_row)
        digest = hashlib.sha1(row["text"].encode()).hexdigest()[:10]
        path = audio_dir / f"phrase_{index:02d}_{digest}.mp3"
        if not path.exists():
            synthesize_voice_v15(row["text"], str(path), voice=content["voice"], rate=content["voice_rate"], pitch=content["voice_pitch"])
        samples = decode_mono(path)
        if len(samples) < SR * 0.5:
            raise RuntimeError(f"Narration phrase {index} is empty or implausibly short")
        row["audio_path"] = str(path)
        row["audio_duration"] = len(samples) / SR
        row["samples"] = samples
        segments.append(row)

    timeline = []
    cursor = 0.0
    previous_chapter = 0
    for index, row in enumerate(segments):
        if index:
            cursor += 0.48 if row["chapter"] != previous_chapter else 0.20
        scene_start = cursor
        cue_start = scene_start + 0.10
        speech_end = cue_start + row["audio_duration"]
        row.update({
            "index": index,
            "scene_start": scene_start,
            "cue_start": cue_start,
            "speech_end": speech_end,
            "scene_end": speech_end + 0.12,
        })
        timeline.append(row)
        cursor = row["scene_end"]
        previous_chapter = row["chapter"]
    raw_total = math.ceil((cursor + 1.15) * FPS) / FPS
    for index, row in enumerate(timeline[:-1]):
        row["scene_end"] = timeline[index + 1]["scene_start"]
    timeline[-1]["scene_end"] = raw_total

    voice = np.zeros(int(round(raw_total * SR)), dtype=np.float32)
    for row in timeline:
        offset = int(round(row["cue_start"] * SR))
        samples = row["samples"]
        voice[offset:offset + len(samples)] = samples
    raw_voice_wav = audio_dir / "voice_raw_timeline.wav"
    write_wav(raw_voice_wav, voice)

    # The script is authored close to two minutes. Only a bounded, pitch-
    # preserving adjustment is allowed; a large mismatch fails instead of
    # producing another over-length preview or an unnaturally fast narrator.
    total_dur = float(content["target_duration_seconds"])
    tempo = raw_total / total_dur
    require_safe_tempo(tempo, "two-minute pilot")
    conformed_wav = audio_dir / "voice_conformed.wav"
    conformed_duration = conform_audio_to_wav(FFMPEG, raw_voice_wav, conformed_wav, tempo)
    if abs(conformed_duration - total_dur) > 0.25:
        raise RuntimeError(f"Narration conformance missed 120 seconds: {conformed_duration:.4f}")
    time_scale = conformed_duration / raw_total
    for row in timeline:
        for key in ("scene_start", "scene_end", "cue_start", "speech_end", "audio_duration"):
            row[key] *= time_scale
    timeline[-1]["scene_end"] = total_dur

    # PCM padding/trimming makes the container exactly 120.000 seconds without
    # changing speech pitch or accumulating per-chapter timestamp drift.
    conformed_samples = decode_mono(conformed_wav)
    exact_voice = np.zeros(int(round(total_dur * SR)), dtype=np.float32)
    copy_count = min(len(conformed_samples), len(exact_voice))
    exact_voice[:copy_count] = conformed_samples[:copy_count]
    exact_voice_wav = audio_dir / "voice_exact_120s.wav"
    write_wav(exact_voice_wav, exact_voice)
    conformance = {
        "raw_duration_seconds": raw_total,
        "target_duration_seconds": total_dur,
        "tempo_ratio": tempo,
        "actual_time_scale": time_scale,
        "conformed_duration_before_exact_padding": conformed_duration,
        "maximum_allowed_tempo_adjustment": 0.06,
    }
    print(f"[EXACT RUNTIME] raw={raw_total:.3f}s target={total_dur:.3f}s tempo={tempo:.5f}", flush=True)
    mix_path = audio_dir / "pilot_mix.m4a"
    mix_cinema_audio_v15(str(exact_voice_wav), total_dur, 0.0, str(mix_path), seed=1953, sfx_plan=[], sound_profile="napoleon_premium")
    return timeline, total_dur, mix_path, conformance


def srt_timestamp(seconds: float) -> str:
    milliseconds = int(round(seconds * 1000))
    hours, milliseconds = divmod(milliseconds, 3600000)
    minutes, milliseconds = divmod(milliseconds, 60000)
    secs, milliseconds = divmod(milliseconds, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{milliseconds:03d}"


def public_plan(timeline: list[dict]) -> list[dict]:
    allowed = ("index", "chapter", "chapter_title", "text", "anchor", "treatment", "headline", "subline", "details", "scene_start", "scene_end", "cue_start", "speech_end", "audio_duration")
    return [{key: row[key] for key in allowed if key in row} for row in timeline]


def render(timeline: list[dict], total_dur: float, mix_path: Path, output: Path) -> None:
    renderer = PilotRenderer(timeline)
    frames = int(round(total_dur * FPS))
    command = [
        FFMPEG, "-y", "-hide_banner", "-loglevel", "warning",
        "-f", "rawvideo", "-vcodec", "rawvideo", "-pix_fmt", "bgr24",
        "-s", f"{W}x{H}", "-r", str(FPS), "-i", "pipe:0", "-i", str(mix_path),
        "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-preset", os.environ.get("PILOT_X264_PRESET", "fast"),
        "-crf", os.environ.get("PILOT_CRF", "18"), "-pix_fmt", "yuv420p", "-r", str(FPS),
        "-c:a", "aac", "-b:a", "256k", "-ar", str(SR), "-ac", "2",
        "-af", "loudnorm=I=-15.7:TP=-2.3:LRA=5",
        "-t", f"{total_dur:.6f}", "-movflags", "+faststart", str(output),
    ]
    process = subprocess.Popen(command, stdin=subprocess.PIPE)
    index = 0
    try:
        for frame_no in range(frames):
            t = frame_no / FPS
            while index + 1 < len(timeline) and t >= timeline[index]["scene_end"] - 1e-6:
                index += 1
            row = timeline[index]
            local = t - row["scene_start"]
            duration = row["scene_end"] - row["scene_start"]
            frame = renderer.frame(index, local, duration)
            process.stdin.write(frame.tobytes())
            if frame_no % (FPS * 10) == 0:
                print(f"[PILOT RENDER] {t:6.1f}/{total_dur:.1f}s | phrase {index + 1:02d}/{len(timeline)}", flush=True)
    finally:
        if process.stdin:
            process.stdin.close()
    if process.wait() != 0:
        raise RuntimeError("Pilot encoding failed")
    if not output.exists() or output.stat().st_size < 1_000_000:
        raise RuntimeError("Pilot output is missing or unexpectedly small")


def parse_loudness(log: str) -> dict:
    summary = log.split("Summary:")[-1]
    result = {}
    for key, pattern in {
        "integrated_lufs": r"\bI:\s*(-?\d+(?:\.\d+)?)\s+LUFS",
        "loudness_range_lu": r"\bLRA:\s*(-?\d+(?:\.\d+)?)\s+LU",
        "true_peak_dbfs": r"\bPeak:\s*(-?\d+(?:\.\d+)?)\s+dBFS",
    }.items():
        match = re.search(pattern, summary)
        result[key] = float(match.group(1)) if match else None
    return result


def qa_video(output: Path, total_dur: float, work: Path, out_dir: Path) -> dict:
    probe = json.loads(subprocess.check_output([
        FFPROBE, "-v", "error", "-show_entries", "format=duration:stream=index,codec_type,codec_name,width,height,r_frame_rate,sample_rate,channels",
        "-of", "json", str(output),
    ]))
    video = next(stream for stream in probe["streams"] if stream["codec_type"] == "video")
    audio = next(stream for stream in probe["streams"] if stream["codec_type"] == "audio")
    duration = float(probe["format"]["duration"])
    assert video["width"] == W and video["height"] == H
    assert video["r_frame_rate"] == f"{FPS}/1"
    assert abs(duration - total_dur) < 0.10, (duration, total_dur)
    assert total_dur == 120.0

    frame_dir = work / "qa_frames"
    frame_dir.mkdir(parents=True, exist_ok=True)
    sheets = []
    stats = []
    times = list(np.arange(0.0, duration, 5.0))
    for start in range(0, len(times), 16):
        sheet = Image.new("RGB", (1920, 1200), (14, 14, 14))
        draw = ImageDraw.Draw(sheet)
        for cell, sample_no in enumerate(range(start, min(start + 16, len(times)))):
            t = float(times[sample_no])
            frame_path = frame_dir / f"frame_{sample_no + 1:03d}_t{int(t):04d}.jpg"
            subprocess.run([FFMPEG, "-y", "-v", "error", "-ss", f"{t:.3f}", "-i", str(output), "-frames:v", "1", "-q:v", "2", str(frame_path)], check=True)
            pixels = cv2.imread(str(frame_path))
            if pixels is None:
                raise RuntimeError(f"QA frame did not decode at {t}")
            gray = cv2.cvtColor(pixels, cv2.COLOR_BGR2GRAY)
            stats.append({"time": round(t, 3), "mean_luma": round(float(gray.mean()), 2), "std_luma": round(float(gray.std()), 2)})
            thumb = Image.fromarray(cv2.cvtColor(cv2.resize(pixels, (480, 270)), cv2.COLOR_BGR2RGB))
            x, y = (cell % 4) * 480, (cell // 4) * 300
            sheet.paste(thumb, (x, y))
            draw.rectangle((x, y + 270, x + 480, y + 300), fill=(14, 14, 14))
            draw.text((x + 12, y + 275), f"{int(t // 60):02d}:{int(t % 60):02d}  /  SAMPLE {sample_no + 1:03d}", font=font(FONT_MONO, 17), fill=IVORY)
        sheet_path = out_dir / f"QA_contact_sheet_{len(sheets) + 1:02d}.jpg"
        sheet.save(sheet_path, quality=91)
        sheets.append(sheet_path.name)

    loudness_log = subprocess.run([FFMPEG, "-hide_banner", "-nostats", "-i", str(output), "-map", "0:a:0", "-af", "ebur128=peak=true", "-f", "null", "-"], text=True, capture_output=True, check=True).stderr
    loudness = parse_loudness(loudness_log)
    assert all(value is not None for value in loudness.values())
    assert min(row["std_luma"] for row in stats) > 4.0, "A visually blank QA frame was detected"
    return {
        "qa": "technical_pass_visual_review_pending",
        "preview_only": True,
        "published": False,
        "scheduled": False,
        "duration_seconds": round(duration, 3),
        "video": video,
        "audio_stream": audio,
        "audio_loudness": loudness,
        "capture_interval_seconds": 5,
        "decoded_sample_count": len(stats),
        "contact_sheets": sheets,
        "frame_statistics": stats,
        "checks": {
            "runtime_exactly_120_seconds_within_0_1s": True,
            "1080p_24fps": True,
            "all_samples_decoded": True,
            "no_blank_sample_detected": True,
            "audio_measured": True,
            "visual_contact_sheet_review": "pending",
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--work-dir", type=Path, default=Path("/tmp/napoleon_reference_style_pilot"))
    parser.add_argument("--output-dir", type=Path, default=HERE)
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args()
    content = json.loads((HERE / "pilot_content.json").read_text())
    validate_content(content)
    if args.validate_only:
        return 0
    args.work_dir.mkdir(parents=True, exist_ok=True)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for stale_sheet in args.output_dir.glob("QA_contact_sheet_*.jpg"):
        stale_sheet.unlink()
    variety = asset_variety_audit(content["segments"])
    asset_sheet = write_asset_contact_sheet(args.output_dir)
    timeline, total_dur, mix_path, conformance = prepare_audio(content, args.work_dir)
    print(f"[PILOT TIMELINE] {total_dur:.3f}s | {len(timeline)} phrases | {sum(len(r['text'].split()) for r in timeline)} words", flush=True)
    edit_durations = [row["scene_end"] - row["scene_start"] for row in timeline]
    plan = {
        "system": "NAPOLEON reference-style pilot — 15 single-use photographs",
        "preview_only": True,
        "published": False,
        "scheduled": False,
        "duration_seconds": total_dur,
        "runtime_conformance": conformance,
        "chapters": 2,
        "anchor_policy": "Fifteen photographs appear once each; five original explanatory graphics; measured narration-linked micro-edits",
        "micro_edit_duration_seconds": {
            "minimum": min(edit_durations),
            "median": statistics.median(edit_durations),
            "maximum": max(edit_durations),
        },
        "narration_text_sha256": NARRATION_SHA256,
        "asset_variety": variety,
        "asset_contact_sheet": asset_sheet.name,
        "source_film_ratio": 0.0,
        "source_film_note": "No exact relevant source film was licence-verified; no unrelated footage was inserted to meet a quota.",
        "promotion": "none",
        "sources": SOURCES,
        "segments": public_plan(timeline),
    }
    (args.output_dir / "visual_plan.json").write_text(json.dumps(plan, indent=2, ensure_ascii=False))
    srt = []
    for index, row in enumerate(timeline, 1):
        srt.extend([str(index), f"{srt_timestamp(row['cue_start'])} --> {srt_timestamp(row['speech_end'] + 0.06)}", row["text"], ""])
    (args.output_dir / "NAPOLEON_Reference_Style_Pilot.srt").write_text("\n".join(srt))
    output = args.output_dir / "NAPOLEON_Reference_Style_Pilot_2min_1080p.mp4"
    render(timeline, total_dur, mix_path, output)
    report = qa_video(output, total_dur, args.work_dir, args.output_dir)
    report["target_duration_seconds"] = 120.0
    report["runtime_conformance"] = conformance
    report["asset_variety"] = variety
    report["asset_contact_sheet"] = asset_sheet.name
    report["checks"]["no_repeated_photograph"] = variety["no_repeated_photograph"]
    report["checks"]["15_single_use_photographs_plus_5_graphics"] = (
        variety["unique_photographs"] == 15 and variety["original_graphics"] == 5
    )
    report["narration"] = {
        "phrases": len(timeline),
        "words": sum(len(row["text"].split()) for row in timeline),
        "voice": content["voice"],
        "text_sha256": NARRATION_SHA256,
        "timing": "Each phrase decoded to PCM; audio, caption and micro-edit share the same measured timeline",
    }
    report["source_film_ratio"] = 0.0
    report["book_midroll"] = False
    report["file_sha256"] = hashlib.sha256(output.read_bytes()).hexdigest()
    (args.output_dir / "qa_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False))
    print(f"[PILOT READY] {output} | {report['duration_seconds']:.3f}s | {report['decoded_sample_count']} QA samples", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

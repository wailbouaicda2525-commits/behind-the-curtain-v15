"""Unique AI cinematic thumbnails for V41 NAPOLEON long-form only.

The documentary itself remains archive-led. AI is used exclusively for YouTube
packaging, and publication fails closed when no fresh AI key art can be made.
Shorts, TikTok and other channels do not call this module.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Dict

from PIL import Image

from thumbnail_v40_idea1 import (
    generate_idea1_keyart_gemini,
    render_idea1_thumbnail,
    split_idea1_headline,
)


_APARTMENT_DIRECTIONS = [
    (
        "A hyper-real architectural cross-section of a Soviet communal apartment block in a snowy blue winter city, "
        "the front wall opened like a detailed museum diorama, several small private family rooms glowing warm amber, "
        "one clearly shared kitchen and a long communal corridor, ordinary residents in period clothing, cinematic realism"
    ),
    (
        "A dramatic cutaway of an old Soviet apartment building at blue hour, separate cramped rooms stacked above and below "
        "a shared kitchen, warm tungsten lamps contrasting with icy cyan windows, authentic mid-century furniture and daily-life "
        "details, premium historical documentary key art, one clear architectural hero composition"
    ),
    (
        "An intimate cinematic dollhouse cutaway inside a Soviet kommunalka, several unrelated families in separate rooms while "
        "the corridor and kitchen connect their lives, rich amber interiors against a cold teal courtyard, highly detailed "
        "photorealistic architecture, emotionally human but not sentimental, fresh editorial composition"
    ),
]

_UNDERGROUND_DIRECTIONS = [
    "A precise cinematic architectural cutaway from a bright historic street into a secret underground tunnel and command chamber, warm amber lamps against deep teal earth, hyper-real documentary diorama",
    "A dramatic underground cross-section with a hidden passage, period machinery and pools of crimson emergency light, crisp realistic soil and concrete layers, one strong central reveal",
    "A wide cinematic cutaway of a covert bunker beneath a city, warm occupied rooms contrasting with cold blue streets above, extremely detailed historical documentary key art",
]

_NAVAL_DIRECTIONS = [
    "A dramatic photorealistic waterline cross-section of the historic vessel with bright cyan sky above and deep turquoise ocean below, one glowing crimson focal detail, crisp documentary key art",
    "A cinematic cutaway of the vessel on the surface and its hidden interior below, warm machinery rooms against cold blue water, high-detail historical realism and a bold uncluttered silhouette",
    "A dramatic naval scene at golden storm hour with a clean cutaway revealing the secret inside the hull, luminous turquoise depths, realistic scale and premium documentary lighting",
]

_AVIATION_SPACE_DIRECTIONS = [
    "A cinematic technical cutaway of the historic aircraft or spacecraft at the decisive moment, luminous amber machinery against deep teal sky, precise photorealistic engineering and dramatic scale",
    "A dramatic launch or flight scene with one clearly revealed internal system, bright atmospheric daylight and a single crimson warning detail, premium historical documentary realism",
    "A bold cinematic silhouette above clouds with a detailed architectural cutaway of the cockpit and machinery, crisp realistic metal, volumetric light and an uncluttered hero composition",
]

_GENERAL_DIRECTIONS = [
    "A high-budget photorealistic historical documentary diorama of the decisive place and moment, warm amber human detail against deep teal shadows, one strong focal reveal and crisp architectural depth",
    "A dramatic cinematic reconstruction of the episode's central location at blue hour, realistic period objects and people, a single crimson point of tension, fresh wide editorial composition",
    "A detailed architectural cross-section of the episode's most important location, hidden interior revealed beneath a realistic exterior, warm tungsten light, cool cyan shadows, premium documentary realism",
    "A sweeping photorealistic historical scene at golden dawn with a clear human-scale focal subject and one intriguing hidden detail, dramatic but credible, rich teal and amber cinematic contrast",
]


def _digest(*parts: Any) -> str:
    return hashlib.sha256("|".join(str(part or "") for part in parts).encode("utf-8")).hexdigest()


def choose_napoleon_ai_art_direction(topic_id: str, title: str, location: str = "", year: Any = "") -> str:
    """Choose a deterministic but episode-specific, subject-matched visual concept."""
    low = " ".join(str(value or "").lower() for value in (topic_id, title, location))
    if any(word in low for word in ("apartment", "kommunalka", "communal", "housing", "soviet home", "soviet homes")):
        choices = _APARTMENT_DIRECTIONS
    elif any(word in low for word in ("tunnel", "bunker", "underground", "subterranean", "mine")):
        choices = _UNDERGROUND_DIRECTIONS
    elif any(word in low for word in ("submarine", "ship", "vessel", "naval", "ocean", "titanic", "lusitania")):
        choices = _NAVAL_DIRECTIONS
    elif any(word in low for word in ("apollo", "rocket", "spacecraft", "aircraft", "airplane", "shuttle", "hindenburg", "earhart")):
        choices = _AVIATION_SPACE_DIRECTIONS
    else:
        choices = _GENERAL_DIRECTIONS
    index = int(_digest(topic_id, title, location, year)[:8], 16) % len(choices)
    return choices[index]


def generate_napoleon_ai_thumbnail(
    topic_id: str,
    title: str,
    brand: str,
    headline_white: str,
    headline_red: str,
    out_jpg: str | Path,
    location: str = "",
    year: Any = "",
) -> Dict[str, Any]:
    """Generate fresh AI key art and render the white + crimson top-bar cover.

    There is deliberately no stock or real-photo fallback: an AI cover is a hard
    publication requirement for this long-form profile.
    """
    out_path = Path(out_jpg)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    keyart_path = out_path.parent / "v41_napoleon_16x9_ai_keyart.jpg"
    metadata_path = out_path.parent / "v41_napoleon_16x9_ai_thumbnail.json"
    direction = choose_napoleon_ai_art_direction(topic_id, title, location, year)
    prompt_subject = (
        f"{title} — {location} ({year}). {direction}. "
        "Compose a completely new episode-specific 16:9 cinematic thumbnail illustration, "
        "with the main visual reveal in the lower two-thirds and clean headroom for a separately rendered headline"
    )
    generated = generate_idea1_keyart_gemini(
        prompt_subject,
        brand,
        keyart_path,
        seed_hint=int(_digest(topic_id, title)[:8], 16),
        aspect="16:9",
        allow_stock_fallback=False,
    )
    if not generated or not Path(generated).exists() or Path(generated).stat().st_size < 12_000:
        raise RuntimeError(
            "[NAPOLEON AI THUMBNAIL REQUIRED] Fresh AI key art could not be generated; "
            "stock, archive and previous-episode covers are forbidden"
        )
    with Image.open(generated) as art:
        art.verify()
    with Image.open(generated) as art:
        if art.width < 640 or art.height < 360:
            raise RuntimeError(f"[NAPOLEON AI THUMBNAIL QA] Key art is too small: {art.size}")

    left, right = split_idea1_headline(headline_white, headline_red, fallback_title=title)
    render_idea1_thumbnail(generated, left, right, out_path)
    with Image.open(out_path) as cover:
        if cover.size != (1280, 720):
            raise RuntimeError(f"[NAPOLEON AI THUMBNAIL QA] Unexpected cover geometry: {cover.size}")

    art_hash = hashlib.sha256(Path(generated).read_bytes()).hexdigest()
    cover_hash = hashlib.sha256(out_path.read_bytes()).hexdigest()
    receipt = {
        "topic_id": topic_id,
        "title": title,
        "ai_generated": True,
        "ai_required": True,
        "stock_fallback": False,
        "inside_video_ai_reconstruction": False,
        "art_direction": direction,
        "prompt_subject": prompt_subject,
        "generator_policy": "V40 multi-tier cinematic AI; no stock fallback",
        "keyart_path": str(generated),
        "keyart_sha256": art_hash,
        "thumbnail_path": str(out_path),
        "thumbnail_sha256": cover_hash,
        "headline_white": left,
        "headline_red": right,
        "width": 1280,
        "height": 720,
    }
    metadata_path.write_text(json.dumps(receipt, indent=2, ensure_ascii=False), encoding="utf-8")
    print(
        f"[NAPOLEON AI THUMBNAIL UNIQUE] {left} + [{right}] | "
        f"keyart={art_hash[:12]}… cover={cover_hash[:12]}…",
        flush=True,
    )
    return receipt

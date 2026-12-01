#!/usr/bin/env python3
"""Official specifications of every platform the pulse publishes to (owner, 2026-12-01: "for each
platform, apply its official specs").  One 9:16 master (1080x1920, H.264 + AAC) serves all three
Shorts surfaces; each platform then receives its OWN packaging:

* TikTok          — the master with the generated cover baked into frame 0 (one frame, 0.00 s),
                    posted with Buffer ``thumbnailOffset = 0`` so the profile grid shows the miniature.
* Facebook Reels  — the untouched master (no cover card in the story), Reels endpoint, description <= 2200 chars.
* YouTube Shorts  — the untouched master as a public Short (<= 180 s), title <= 100 chars ending in
                    "#Shorts", description <= 5000 chars, <= 20 tags, category 27 (Education), and the
                    custom Shorts thumbnail: portrait 1080x1920 JPEG (< 2 MB) rendered from the SAME cover idea.

``check_video`` fails closed before anything is published when the master violates a spec.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

PLATFORM_SPECS: dict[str, dict[str, Any]] = {
    "tiktok": {
        "surface": "TikTok video", "aspect": "9:16", "width": 1080, "height": 1920,
        "min_seconds": 3.0, "max_seconds": 600.0, "video_codec": "h264", "audio_codec": "aac",
        "cover": "generated cover in frame 0 (1/30 s) + Buffer thumbnailOffset = 0", "caption_max_chars": 2200,
    },
    "facebook_reels": {
        "surface": "Facebook Reel", "aspect": "9:16", "width": 1080, "height": 1920,
        "min_seconds": 3.0, "max_seconds": 90.0, "video_codec": "h264", "audio_codec": "aac",
        "cover": "untouched master; Facebook picks the frame", "description_max_chars": 2200,
    },
    "youtube_shorts": {
        "surface": "YouTube Short", "aspect": "9:16", "width": 1080, "height": 1920,
        "min_seconds": 1.0, "max_seconds": 180.0, "video_codec": "h264", "audio_codec": "aac",
        "cover": "portrait 1080x1920 JPEG < 2 MB, rendered from the same cover idea",
        "title_max_chars": 100, "description_max_chars": 5000, "tags_max": 20, "category_id": "27",
        "thumbnail_width": 1080, "thumbnail_height": 1920, "thumbnail_max_bytes": 2_000_000,
    },
}


def spec(platform: str) -> dict[str, Any]:
    try:
        return PLATFORM_SPECS[platform]
    except KeyError as exc:
        raise KeyError(f"unknown platform {platform!r}; known: {sorted(PLATFORM_SPECS)}") from exc


def check_video(video: Path | str, platform: str, probe: dict[str, Any] | None = None) -> dict[str, Any]:
    """Fail closed unless the master matches the official spec of ``platform``.  Returns the checked facts."""
    rules = spec(platform)
    if probe is None:
        from tiktok_oneframe_cover import probe_video

        probe = probe_video(video)
    width, height, duration = int(probe.get("width") or 0), int(probe.get("height") or 0), float(probe.get("duration") or 0)
    problems = []
    if (width, height) != (rules["width"], rules["height"]):
        problems.append(f"resolution {width}x{height} != official {rules['width']}x{rules['height']} ({rules['aspect']})")
    if not rules["min_seconds"] <= duration <= rules["max_seconds"]:
        problems.append(f"duration {duration:.2f}s outside official {rules['min_seconds']:g}..{rules['max_seconds']:g}s")
    if not probe.get("audio", True):
        problems.append("no audio stream")
    if problems:
        raise RuntimeError(f"{rules['surface']} official spec violated by {video}: " + "; ".join(problems))
    return {"platform": platform, "surface": rules["surface"], "width": width, "height": height,
            "duration_seconds": round(duration, 3), "fps": probe.get("fps"), "audio": bool(probe.get("audio", True)),
            "cover": rules["cover"]}


def check_all(video: Path | str, platforms: list[str], probe: dict[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    """Check every platform against ONE probe of the master (ffprobe is expensive)."""
    if probe is None:
        from tiktok_oneframe_cover import probe_video

        probe = probe_video(video)
    return {platform: check_video(video, platform, probe) for platform in platforms}


def youtube_title(title: str, max_chars: int = 100) -> str:
    """Official limit: <= 100 chars, and the Shorts marker."""
    clean = " ".join(str(title or "").split())
    suffix = " #Shorts"
    if clean.lower().endswith("#shorts"):
        return clean[:max_chars]
    return (clean[: max_chars - len(suffix)] + suffix)[:max_chars]


def youtube_description(caption: str, topic: str = "", max_chars: int = 5000) -> str:
    body = " ".join(str(caption or "").split())
    trailer = (
        f"\n\n{topic}\n\n#Shorts #History #ColdWar #Documentary #BehindTheCurtain\n\n"
        "Sourced archival footage and photographs only. Behind The Curtain."
    )
    room = max(0, max_chars - len(trailer))
    return (body[:room].rstrip() + trailer)[:max_chars] if body else trailer.lstrip()[:max_chars]


def youtube_tags(topic: str, base: tuple[str, ...] = ("behind the curtain", "history", "cold war", "documentary",
                                                        "shorts", "declassified"), max_tags: int = 20) -> list[str]:
    tags = [t for t in (*base, str(topic or "").strip().lower()) if t]
    return tags[:max_tags]


def check_youtube_thumbnail(path: Path | str) -> dict[str, Any]:
    """Portrait Shorts thumbnail (9:16), JPEG/PNG, < 2 MB."""
    from PIL import Image

    rules = spec("youtube_shorts")
    path = Path(path)
    size = path.stat().st_size
    with Image.open(path) as image:
        width, height, fmt = image.size[0], image.size[1], image.format
    problems = []
    if (width, height) != (rules["thumbnail_width"], rules["thumbnail_height"]):
        problems.append(f"thumbnail {width}x{height} != expected Shorts portrait 1080x1920")
    if size >= rules["thumbnail_max_bytes"]:
        problems.append(f"thumbnail {size} bytes >= 2 MB")
    if fmt not in {"JPEG", "PNG"}:
        problems.append(f"thumbnail format {fmt} not JPEG/PNG")
    if problems:
        raise RuntimeError("YouTube thumbnail official spec violated: " + "; ".join(problems))
    return {"width": width, "height": height, "format": fmt, "bytes": size}


__all__ = ["PLATFORM_SPECS", "spec", "check_video", "check_all", "youtube_title", "youtube_description",
           "youtube_tags", "check_youtube_thumbnail"]

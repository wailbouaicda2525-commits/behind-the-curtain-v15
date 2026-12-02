"""Deterministic voice and archival-montage variety for NAPOLEON VVS.

Selections are keyed by story id but exclude the previous 19 published choices, so
all 20 options are used before a repeat can occur. The history/receipt stores the IDs.
"""
from __future__ import annotations

import hashlib
from typing import Any

VOICE_PROFILES: tuple[dict[str, str], ...] = (
    {"id": "gb-ryan", "voice": "en-GB-RyanNeural", "rate": "+6%", "pitch": "-1Hz"},
    {"id": "gb-thomas", "voice": "en-GB-ThomasNeural", "rate": "+4%", "pitch": "-1Hz"},
    {"id": "gb-libby", "voice": "en-GB-LibbyNeural", "rate": "+5%", "pitch": "+0Hz"},
    {"id": "gb-sonia", "voice": "en-GB-SoniaNeural", "rate": "+4%", "pitch": "+0Hz"},
    {"id": "gb-maisie", "voice": "en-GB-MaisieNeural", "rate": "+5%", "pitch": "+0Hz"},
    {"id": "us-andrew", "voice": "en-US-AndrewNeural", "rate": "+5%", "pitch": "-1Hz"},
    {"id": "us-aria", "voice": "en-US-AriaNeural", "rate": "+4%", "pitch": "+0Hz"},
    {"id": "us-ava", "voice": "en-US-AvaNeural", "rate": "+5%", "pitch": "+0Hz"},
    {"id": "us-brian", "voice": "en-US-BrianNeural", "rate": "+4%", "pitch": "-1Hz"},
    {"id": "us-christopher", "voice": "en-US-ChristopherNeural", "rate": "+5%", "pitch": "-1Hz"},
    {"id": "us-emma", "voice": "en-US-EmmaNeural", "rate": "+4%", "pitch": "+0Hz"},
    {"id": "us-eric", "voice": "en-US-EricNeural", "rate": "+5%", "pitch": "-1Hz"},
    {"id": "us-guy", "voice": "en-US-GuyNeural", "rate": "+4%", "pitch": "-1Hz"},
    {"id": "us-jenny", "voice": "en-US-JennyNeural", "rate": "+5%", "pitch": "+0Hz"},
    {"id": "us-michelle", "voice": "en-US-MichelleNeural", "rate": "+4%", "pitch": "+0Hz"},
    {"id": "us-roger", "voice": "en-US-RogerNeural", "rate": "+5%", "pitch": "-1Hz"},
    {"id": "us-steffan", "voice": "en-US-SteffanNeural", "rate": "+4%", "pitch": "-1Hz"},
    {"id": "au-natasha", "voice": "en-AU-NatashaNeural", "rate": "+5%", "pitch": "+0Hz"},
    {"id": "au-william", "voice": "en-AU-WilliamNeural", "rate": "+4%", "pitch": "-1Hz"},
    {"id": "ca-liam", "voice": "en-CA-LiamNeural", "rate": "+5%", "pitch": "-1Hz"},
)

_STILL_ORDERS = (
    (0, 1, 2, 3, 4, 5, 6),
    (0, 6, 5, 4, 3, 2, 1),
    (0, 2, 4, 6, 1, 3, 5),
    (0, 3, 6, 2, 5, 1, 4),
)
_CLIP_ORDERS = (
    (0, 1, 2, 3),
    (0, 2, 1, 3),
    (0, 3, 1, 2),
    (0, 1, 3, 2),
    (0, 2, 3, 1),
)
_MOTION_STYLES = ("slow_push", "slow_pull", "gentle_left", "gentle_right")
_CLIP_SECONDS = (6.0, 6.5, 7.0, 7.5, 8.0)


def _make_edit_templates() -> tuple[dict[str, Any], ...]:
    templates = []
    for clip_index, clip_order in enumerate(_CLIP_ORDERS):
        for still_index, still_order in enumerate(_STILL_ORDERS):
            number = clip_index * len(_STILL_ORDERS) + still_index + 1
            templates.append({
                "id": f"archive-cut-{number:02d}",
                "clip_order": list(clip_order),
                "still_order": list(still_order),
                "clip_seconds": _CLIP_SECONDS[(clip_index + still_index) % len(_CLIP_SECONDS)],
                "still_motion": _MOTION_STYLES[(clip_index * 2 + still_index) % len(_MOTION_STYLES)],
                "cut_style": "clean archival cuts; no fabricated shots or effects",
            })
    return tuple(templates)


EDIT_TEMPLATES: tuple[dict[str, Any], ...] = _make_edit_templates()
RECENT_CHOICES = 19
LEGACY_DEFAULTS = {"voice_profile_id": "gb-ryan", "edit_template_id": "archive-cut-01"}


def _choose(story_id: str, history: list[dict], field: str, pool: tuple[dict[str, Any], ...]) -> dict[str, Any]:
    if not story_id:
        raise ValueError("A stable story id is required for reproducible variety selection")
    recent = set()
    for row in reversed(history or []):
        choice = str(row.get(field) or "")
        if not choice and row.get("id") and not str(row.get("status") or "").startswith("skipped"):
            # Historical generator runs used Ryan and archive-cut-01 before IDs were saved.
            choice = LEGACY_DEFAULTS.get(field, "")
        if choice:
            recent.add(choice)
            if len(recent) >= RECENT_CHOICES:
                break
    available = [option for option in pool if str(option["id"]) not in recent]
    if not available:  # defensive for malformed/legacy history with duplicate entries
        available = list(pool)
    digest = hashlib.sha256(f"{field}|{story_id}".encode("utf-8")).digest()
    return dict(available[int.from_bytes(digest[:8], "big") % len(available)])


def choose_voice_profile(story_id: str, history: list[dict]) -> dict[str, Any]:
    """Pick one of 20 voices, with no repeat within the prior 19 published stories."""
    return _choose(story_id, history, "voice_profile_id", VOICE_PROFILES)


def choose_edit_template(story_id: str, history: list[dict]) -> dict[str, Any]:
    """Pick one of 20 distinct montage cuts, with no repeat within the prior 19 stories."""
    return _choose(story_id, history, "edit_template_id", EDIT_TEMPLATES)

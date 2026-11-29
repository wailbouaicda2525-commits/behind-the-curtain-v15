"""SUPERNOVA — shared visual policy, build lock, and publication safety.

The owner has approved the design direction but has NOT approved publishing.  Every
publisher must call assert_publish_unlocked() immediately before its first network
write.  The default is deliberately fail-closed.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

SYSTEM_NAME = "SUPERNOVA"
SYSTEM_VERSION = "1.0-build"
UNLOCK_TOKEN = "OWNER-APPROVED-SUPERNOVA-GO-LIVE"

DESIGN: Dict[str, Any] = {
    "language": "en",
    "canvas": "16:9",
    "archive_first": True,
    "preserve_archive_aspect_ratio": True,
    "expert_or_talking_head": False,
    "picture_in_picture": False,
    "caption_words_per_phrase": 7,
    "caption_lines_max": 2,
    "caption_primary_rgb": [248, 249, 250],
    "caption_emphasis_rgb": [246, 191, 58],
    "caption_safe_bottom_fraction": 0.085,
    "voice_indicator": "tiny_optional",
    "voice_indicator_max_width_fraction": 0.055,
    "source_label": "small_mandatory",
    "reconstruction_label": "DRAMATIC RECONSTRUCTION",
    "effects_policy": "restrained_and_evidence_led",
    "sound_policy": "narration_first_cinematic_ducked",
}


def publishing_enabled() -> bool:
    flag = os.environ.get("SUPERNOVA_PUBLISH_ENABLED", "0").strip().lower()
    token = os.environ.get("SUPERNOVA_APPROVAL_TOKEN", "").strip()
    return flag in {"1", "true", "yes", "on"} and token == UNLOCK_TOKEN


def assert_publish_unlocked(surface: str = "video") -> None:
    """Fail closed before any YouTube/Meta/TikTok/Buffer video network write."""
    if not publishing_enabled():
        raise RuntimeError(
            f"[SUPERNOVA PUBLISH LOCK] {surface} is blocked. Build/QA only; "
            "the owner has not issued the explicit go-live unlock."
        )


def force_dry_run(requested_dry_run: bool = False) -> bool:
    """While locked, all orchestrators behave as dry runs even if a workflow says public."""
    return bool(requested_dry_run) or not publishing_enabled()


def scheduled_build_is_held(event_name: str | None = None) -> bool:
    """Do not burn production compute on scheduled jobs while SUPERNOVA is still locked."""
    event = (event_name if event_name is not None else os.environ.get("GITHUB_EVENT_NAME", "")).strip()
    return event == "schedule" and not publishing_enabled()


def write_build_manifest(path: str | Path, channel: str, extra: Dict[str, Any] | None = None) -> str:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    payload: Dict[str, Any] = {
        "system": SYSTEM_NAME,
        "version": SYSTEM_VERSION,
        "channel": channel,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "publishing_unlocked": publishing_enabled(),
        "design": DESIGN,
    }
    if extra:
        payload["build"] = extra
    p.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(p)

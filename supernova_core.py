"""SUPERNOVA — shared visual policy, scoped publication locks, and safety.

General publishing remains fail-closed. Scoped exceptions exist only for explicitly
owner-approved jobs: the legacy Facebook Reels warm-up and the one-daily Behind The
Curtain NAPOLEON TikTok/Facebook distribution. Non-Reel Facebook formats stay blocked.
Every publisher must call assert_publish_unlocked() before its first network write.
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
FB_REELS_UNLOCK_TOKEN = "OWNER-APPROVED-FACEBOOK-REELS-WARMUP-2026-11-30"
NAPOLEON_UNLOCK_TOKEN = "OWNER-APPROVED-NAPOLEON-BTC-DAILY-2026-12-01"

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


def facebook_reels_publishing_enabled() -> bool:
    """Scoped owner unlock: Facebook Reels warm-up only, never other surfaces."""
    flag = os.environ.get("FACEBOOK_REELS_PUBLISH_ENABLED", "0").strip().lower()
    token = os.environ.get("FACEBOOK_REELS_APPROVAL_TOKEN", "").strip()
    return flag in {"1", "true", "yes", "on"} and token == FB_REELS_UNLOCK_TOKEN


def napoleon_publishing_enabled() -> bool:
    """Scoped owner unlock for the one-daily BTC NAPOLEON distribution job."""
    flag = os.environ.get("NAPOLEON_PUBLISH_ENABLED", "0").strip().lower()
    token = os.environ.get("NAPOLEON_APPROVAL_TOKEN", "").strip()
    job = os.environ.get("NAPOLEON_JOB", "0").strip().lower()
    return (
        flag in {"1", "true", "yes", "on"}
        and job in {"1", "true", "yes", "on"}
        and token == NAPOLEON_UNLOCK_TOKEN
    )


def _is_facebook_reel_surface(surface: str) -> bool:
    return str(surface or "").strip().lower().startswith("facebook reel")


def assert_publish_unlocked(surface: str = "video") -> None:
    """Fail closed except for explicitly scoped, owner-approved publication jobs."""
    normalized = str(surface or "").strip().lower()
    if normalized.startswith("facebook") and not _is_facebook_reel_surface(surface):
        raise RuntimeError(f"[FACEBOOK REELS-ONLY POLICY] {surface} is disabled; only Reels may publish")
    if napoleon_publishing_enabled() and (
        _is_facebook_reel_surface(surface) or normalized.startswith("tiktok")
    ):
        return
    if _is_facebook_reel_surface(surface) and facebook_reels_publishing_enabled():
        return
    if not publishing_enabled():
        raise RuntimeError(
            f"[SUPERNOVA PUBLISH LOCK] {surface} is blocked. Only an owner-approved "
            "scoped publication job may write to a platform."
        )


def force_dry_run(requested_dry_run: bool = False) -> bool:
    """Keep every surface dry-run except an explicitly scoped Facebook Reels job."""
    is_fb_job = os.environ.get("FACEBOOK_REELS_JOB", "0").strip().lower() in {"1", "true", "yes", "on"}
    if is_fb_job and facebook_reels_publishing_enabled():
        return bool(requested_dry_run)
    return bool(requested_dry_run) or not publishing_enabled()


def scheduled_build_is_held(event_name: str | None = None) -> bool:
    """Hold locked scheduled builds, except the owner-approved Facebook Reels warm-up."""
    event = (event_name if event_name is not None else os.environ.get("GITHUB_EVENT_NAME", "")).strip()
    is_fb_job = os.environ.get("FACEBOOK_REELS_JOB", "0").strip().lower() in {"1", "true", "yes", "on"}
    if is_fb_job and facebook_reels_publishing_enabled():
        return False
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

"""V41 publication guard for the approved Behind The Curtain NAPOLEON adapter.

V41 remains the operating/production system. NAPOLEON is only the approved
Shorts format. This module authorizes exactly the two distribution writes the
owner requested; it does not replace, redefine, or unlock any other V41 surface.
"""
from __future__ import annotations

import os

V41_SYSTEM = "V41"
NAPOLEON_FORMAT = "NAPOLEON"
V41_NAPOLEON_TOKEN = "OWNER-APPROVED-V41-NAPOLEON-BTC-DAILY-2026-12-01"
ALLOWED_SURFACES = {"tiktok", "facebook_reel"}


def assert_v41_napoleon_distribution(surface: str) -> None:
    normalized = str(surface or "").strip().lower()
    enabled = os.environ.get("V41_NAPOLEON_PUBLISH_ENABLED", "0").strip().lower()
    job = os.environ.get("V41_NAPOLEON_JOB", "0").strip().lower()
    token = os.environ.get("V41_NAPOLEON_APPROVAL_TOKEN", "").strip()
    if normalized not in ALLOWED_SURFACES:
        raise RuntimeError(f"[V41 POLICY] Publication surface is not approved: {surface}")
    if not (
        enabled in {"1", "true", "yes", "on"}
        and job in {"1", "true", "yes", "on"}
        and token == V41_NAPOLEON_TOKEN
    ):
        raise RuntimeError(
            f"[V41 PUBLISH LOCK] {surface} is blocked; the scoped Behind The Curtain "
            "NAPOLEON distribution approval is missing."
        )

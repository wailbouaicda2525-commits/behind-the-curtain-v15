"""Fail-closed V41 guard for Behind The Curtain YouTube long-form publishing."""
from __future__ import annotations

import os

TOKEN = "OWNER-APPROVED-V41-NAPOLEON-16X9-DAILY-LONGFORM"


def assert_v41_longform_publish() -> None:
    job = os.environ.get("V41_LONGFORM_JOB", "0").strip().lower()
    enabled = os.environ.get("V41_LONGFORM_PUBLISH_ENABLED", "0").strip().lower()
    token = os.environ.get("V41_LONGFORM_APPROVAL_TOKEN", "").strip()
    if not (
        job in {"1", "true", "yes", "on"}
        and enabled in {"1", "true", "yes", "on"}
        and token == TOKEN
    ):
        raise RuntimeError(
            "[V41 LONGFORM LOCK] Behind The Curtain YouTube upload is blocked; "
            "the scoped daily long-form approval is missing."
        )

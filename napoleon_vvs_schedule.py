#!/usr/bin/env python3
"""Clock policy for the permanent NAPOLEON VVS four-story daily release.

The workflow starts each build 75 minutes before the public slot.  All public
slot labels and the go-live date are evaluated in Africa/Algiers so the daily
quota remains four even when a UTC date boundary is crossed.
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
from dataclasses import dataclass
from zoneinfo import ZoneInfo

UTC = dt.timezone.utc
ALGIERS = ZoneInfo("Africa/Algiers")
PRODUCTION_SYSTEM = "NAPOLEON VVS"
START_LOCAL_DATE = dt.date(2026, 11, 25)


@dataclass(frozen=True)
class Slot:
    name: str
    target_hour_utc: int
    target_minute_utc: int
    audience: str
    local_label: str


# Cron starts the build at xx:15.  The target is 75 minutes later.
SLOTS = {
    "15 16 * * *": Slot("eu-1830", 17, 30, "Europe peak", "18:30"),
    "15 18 * * *": Slot("eu-2030", 19, 30, "Europe peak", "20:30"),
    "15 22 * * *": Slot("us-0030", 23, 30, "America peak", "00:30"),
    "15 0 * * *": Slot("us-0230", 1, 30, "America peak", "02:30"),
}


def resolve_slot(schedule_expression: str, now_utc: dt.datetime | None = None) -> dict:
    """Resolve one GitHub cron expression to the nearest intended public slot."""
    if schedule_expression not in SLOTS:
        raise ValueError(f"Unknown NAPOLEON VVS schedule expression: {schedule_expression!r}")
    slot = SLOTS[schedule_expression]
    now = now_utc or dt.datetime.now(UTC)
    if now.tzinfo is None:
        now = now.replace(tzinfo=UTC)
    else:
        now = now.astimezone(UTC)

    candidates = [
        dt.datetime.combine(
            now.date() + dt.timedelta(days=offset),
            dt.time(slot.target_hour_utc, slot.target_minute_utc, tzinfo=UTC),
        )
        for offset in (-1, 0, 1)
    ]
    target = min(candidates, key=lambda value: abs(value - now))
    local_target = target.astimezone(ALGIERS)
    return {
        "run": local_target.date() >= START_LOCAL_DATE,
        "slot": slot.name,
        "audience": slot.audience,
        "target_utc": target.isoformat().replace("+00:00", "Z"),
        "target_local": local_target.isoformat(),
        "local_date": local_target.date().isoformat(),
        "local_time": local_target.strftime("%H:%M"),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--schedule", default=os.environ.get("SCHEDULE_EXPR", ""))
    parser.add_argument("--github-output", default=os.environ.get("GITHUB_OUTPUT", ""))
    args = parser.parse_args()
    result = resolve_slot(args.schedule)
    print(
        f"[{PRODUCTION_SYSTEM}] slot={result['slot']} audience={result['audience']} "
        f"target={result['target_local']} run={result['run']}"
    )
    if args.github_output:
        with open(args.github_output, "a", encoding="utf-8") as handle:
            for key, value in result.items():
                if isinstance(value, bool):
                    value = str(value).lower()
                handle.write(f"{key}={value}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Clock policy for the SECOND Behind The Curtain TikTok channel.

Owner request (2026-12-01): two TikTok channels; the second one publishes a
different story every 4 hours at a random minute so the two channels never look
like one bot mirroring itself (anti-duplicate / anti-spam posture).

How it works
------------
* GitHub cron fires every 4 hours (``0 3,7,11,15,19,23 * * *`` UTC).  Each run
  resolves one slot, builds a NEW story (never a topic already used by either
  channel), then waits until ``anchor + random(70..135 min)`` and publishes.
* The random minute comes from ``random.SystemRandom`` and is re-rolled until it
  differs from the last 12 publication minutes of this channel (never the same
  clock minute twice).
* Windows are chosen so the six daily posts land in the audience's good hours
  (US lunch / US 4 PM peak / US evening prime / EU morning / EU prime …) while
  staying >= 30 min away from the first channel's fixed VVS slots.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import random
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo

UTC = dt.timezone.utc
ALGIERS = ZoneInfo("Africa/Algiers")
EASTERN = ZoneInfo("America/New_York")
PRODUCTION_SYSTEM = "NAPOLEON VVS · TIKTOK CHANNEL 2"
START_LOCAL_DATE = dt.date(2026, 12, 1)
HISTORY_PATH = Path("state/napoleon_vvs_history_ch2.json")
DEFAULT_JITTER = (70, 135)  # publish = anchor + random minutes (the build normally needs ~60 min)
PRIMARY_FIXED_SLOTS_UTC = ((17, 30), (19, 30), (23, 30), (1, 30))   # channel 1 VVS slots
MIN_DISTANCE_TO_PRIMARY_MINUTES = 30                                   # never too close to channel 1
RECENT_MINUTES_REMEMBERED = 12
MAX_REROLLS = 40


@dataclass(frozen=True)
class Slot:
    name: str
    anchor_hour_utc: int
    audience: str
    jitter: tuple[int, int] = DEFAULT_JITTER


# Build anchors (UTC).  Publish window = anchor + jitter minutes; every window stays
# >= MIN_DISTANCE_TO_PRIMARY_MINUTES away from the primary channel's fixed VVS slots.
SLOTS = {
    "0 3 * * *": Slot("us-late", 3, "US late night · 23:10–00:15 ET"),
    "0 7 * * *": Slot("eu-morning", 7, "EU morning · 09:10–10:15 CET"),
    "0 11 * * *": Slot("us-morning", 11, "US morning scroll · 07:10–08:15 ET"),
    "0 15 * * *": Slot("us-lunch", 15, "US lunch + EU after-work · 11:10–11:50 ET / 17:10–17:50 CET", (70, 110)),
    "0 19 * * *": Slot("us-afternoon", 19, "US 4 PM peak + EU prime · 15:10–16:15 ET / 21:10–22:15 CET"),
    "0 23 * * *": Slot("us-prime", 23, "US evening prime · 19:10–19:55 ET", (70, 115)),
}


def _iso_z(value: dt.datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def recent_minutes(history: list[dict]) -> set[str]:
    """UTC HH:MM of the latest publications of this channel."""
    stamps = []
    for row in history or []:
        raw = str(row.get("accepted_at_utc") or row.get("target_utc") or "").strip()
        if not raw:
            continue
        try:
            stamps.append(dt.datetime.fromisoformat(raw.replace("Z", "+00:00")).astimezone(UTC))
        except ValueError:
            continue
    stamps.sort(reverse=True)
    return {stamp.strftime("%H:%M") for stamp in stamps[:RECENT_MINUTES_REMEMBERED]}


def next_anchor_expression(now: dt.datetime) -> str:
    """For manual dispatches (no cron): the slot whose build anchor comes up next."""
    upcoming = []
    for expression, slot in SLOTS.items():
        anchor = now.replace(hour=slot.anchor_hour_utc, minute=0, second=0, microsecond=0)
        if anchor <= now:
            anchor += dt.timedelta(days=1)
        upcoming.append((anchor, expression))
    return min(upcoming)[1]


def resolve_slot(schedule_expression: str, now_utc: dt.datetime | None = None,
                 history: list[dict] | None = None, rng: random.Random | None = None) -> dict:
    """Resolve one GitHub cron expression to the next anchor + a fresh random publish minute."""
    now = now_utc or dt.datetime.now(UTC)
    if now.tzinfo is None:
        now = now.replace(tzinfo=UTC)
    else:
        now = now.astimezone(UTC)
    if not str(schedule_expression or "").strip():
        schedule_expression = next_anchor_expression(now)
    if schedule_expression not in SLOTS:
        raise ValueError(f"Unknown NAPOLEON channel-2 schedule expression: {schedule_expression!r}")
    slot = SLOTS[schedule_expression]

    candidates = [
        dt.datetime.combine(
            now.date() + dt.timedelta(days=offset),
            dt.datetime.min.time().replace(hour=slot.anchor_hour_utc, tzinfo=UTC),
        )
        for offset in (-1, 0, 1)
    ]
    anchor = min(candidates, key=lambda value: abs(value - now))
    rng = rng or random.SystemRandom()
    taken = recent_minutes(history or [])
    jitter_min, jitter_max = slot.jitter
    target = anchor + dt.timedelta(minutes=jitter_max)
    for _ in range(MAX_REROLLS):
        candidate = anchor + dt.timedelta(minutes=rng.randint(jitter_min, jitter_max))
        target = candidate
        if candidate.strftime("%H:%M") not in taken:
            break

    local_target = target.astimezone(ALGIERS)
    return {
        "run": local_target.date() >= START_LOCAL_DATE,
        "slot": slot.name,
        "audience": slot.audience,
        "anchor_utc": _iso_z(anchor),
        "target_utc": _iso_z(target),
        "target_local": local_target.isoformat(),
        "target_eastern": target.astimezone(EASTERN).strftime("%Y-%m-%d %H:%M %Z"),
        "local_date": local_target.date().isoformat(),
        "local_time": local_target.strftime("%H:%M"),
        "utc_minute": target.strftime("%H:%M"),
        "production_system": PRODUCTION_SYSTEM,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--schedule", default=os.environ.get("SCHEDULE_EXPR", ""))
    parser.add_argument("--github-output", default=os.environ.get("GITHUB_OUTPUT", ""))
    parser.add_argument("--history", default=str(HISTORY_PATH))
    args = parser.parse_args()
    history = []
    if Path(args.history).exists():
        history = json.loads(Path(args.history).read_text(encoding="utf-8"))
    result = resolve_slot(args.schedule, history=history)
    print(
        f"[{PRODUCTION_SYSTEM}] slot={result['slot']} audience={result['audience']} "
        f"anchor={result['anchor_utc']} -> random publish={result['target_utc']} "
        f"({result['target_eastern']} | {result['local_time']} Algiers) run={result['run']}"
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

#!/usr/bin/env python3
"""Clock policy for the ENDLESS NAPOLEON VVS pulse: one story every 4–5 hours, 24/7, forever.

Owner request (2026-12-01): "a video every 4 to 5 hours, no days off, endlessly".
The clock is purely interval-based — no slots, no peak-hour logic, no daily quota:

* A GitHub cron fires every 30 minutes (`*/30 * * * *`).  Each pulse reads the
  publication history and computes the next target from the LAST publication:
  ``target = last + 240 min + r`` where ``r`` is a deterministic pseudo-random
  0..60 min (seeded by the last post's id + time, so every pulse agrees on the
  same target until a new post lands).  Nothing is "due" before
  ``target - BUILD_LEAD_MINUTES``; a pulse that is not due exits in seconds.
* When due, the pulse builds a NEW story (never used before), waits until the
  target if the build was quick, publishes to TikTok (+ Facebook Reels) and
  writes the history — which seeds the next 4–5 h interval.
* The publisher itself refuses to post twice within ``NAPOLEON_MIN_PUBLISH_INTERVAL_HOURS``
  (default 4 h), so no workflow combination can ever double-post.
* Content never runs out: after the curated catalog the generator keeps
  discovering sourced event stories from live Wikipedia categories.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
from zoneinfo import ZoneInfo

UTC = dt.timezone.utc
ALGIERS = ZoneInfo("Africa/Algiers")
EASTERN = ZoneInfo("America/New_York")
PRODUCTION_SYSTEM = "NAPOLEON VVS · ENDLESS PULSE"
HISTORY_PATH = Path("state/napoleon_vvs_history.json")
INTERVAL_MIN_MINUTES = 240        # 4 h
INTERVAL_MAX_MINUTES = 300        # 5 h
BUILD_LEAD_MINUTES = 25           # start building this long before the target
# The real publication instant is accepted_at_utc (written when TikTok accepted the post).
# release_at_utc is only the generator's nominal queue time and may sit days in the future,
# so it is a fallback for old rows that never recorded accepted_at_utc.  target_utc is a
# plan, never a publication, and is deliberately ignored here.
TIME_FIELDS = ("accepted_at_utc", "release_at_utc")


def parse_utc(value: str) -> dt.datetime | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        parsed = dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def latest_publish(history: list[dict]) -> tuple[dt.datetime | None, str]:
    """Most recent publication instant and the id of that story (None, "" when never published)."""
    best: dt.datetime | None = None
    best_id = ""
    for row in history or []:
        for field in TIME_FIELDS:                     # first stamp a row has = its publication
            stamp = parse_utc(str(row.get(field) or ""))
            if stamp:
                if best is None or stamp > best:
                    best, best_id = stamp, str(row.get("id") or "")
                break
    return best, best_id


def interval_minutes(seed_text: str) -> int:
    """Deterministic 240..300 minutes for a given last post (same seed -> same interval)."""
    digest = hashlib.sha256(seed_text.encode("utf-8")).digest()
    return INTERVAL_MIN_MINUTES + int.from_bytes(digest[:4], "big") % (INTERVAL_MAX_MINUTES - INTERVAL_MIN_MINUTES + 1)


def next_target(history: list[dict]) -> tuple[dt.datetime | None, int, str]:
    """(target, interval_minutes, seed) — None means: never published, go now."""
    last, last_id = latest_publish(history)
    if last is None:
        return None, 0, ""
    seed = f"{last_id}|{last.isoformat()}"
    return last + dt.timedelta(minutes=interval_minutes(seed)), interval_minutes(seed), seed


def resolve_pulse(history: list[dict], now_utc: dt.datetime | None = None, force: bool = False) -> dict:
    """Decide this pulse.  ``force`` is the OWNER-authorized "publish now" (workflow_dispatch):
    publish immediately and let this publication seed the next 4–5 h interval."""
    now = now_utc or dt.datetime.now(UTC)
    if now.tzinfo is None:
        now = now.replace(tzinfo=UTC)
    else:
        now = now.astimezone(UTC)
    target, interval, seed = next_target(history)
    last, last_id = latest_publish(history)
    if force or target is None:
        target = now                                   # publish immediately; this post seeds the next interval
    due = force or now >= target - dt.timedelta(minutes=BUILD_LEAD_MINUTES)
    local = target.astimezone(ALGIERS)
    return {
        "due": str(due).lower(),
        "forced": str(bool(force)).lower(),
        "last_publish_utc": last.isoformat().replace("+00:00", "Z") if last else "",
        "last_story_id": last_id,
        "interval_minutes": interval,
        "target_utc": target.isoformat().replace("+00:00", "Z") if target else now.isoformat().replace("+00:00", "Z"),
        "wait_seconds": max(0, int((target - now).total_seconds())) if target else 0,
        "target_local": local.isoformat(),
        "target_eastern": target.astimezone(EASTERN).strftime("%Y-%m-%d %H:%M %Z"),
        "local_date": local.date().isoformat(),
        "local_time": local.strftime("%H:%M"),
        "slot": f"pulse{'-now' if force else ''}-{local.strftime('%Y%m%d-%H%M')}",
        "seed": seed,
        "production_system": PRODUCTION_SYSTEM,
    }


def too_soon(history: list[dict], now_utc: dt.datetime | None = None, min_hours: float = 4.0) -> tuple[bool, str]:
    """Publisher guard: True when the last publication is more recent than min_hours."""
    if min_hours <= 0:
        return False, ""
    now = now_utc or dt.datetime.now(UTC)
    now = now if now.tzinfo else now.replace(tzinfo=UTC)
    last, _last_id = latest_publish(history)
    if last is None:
        return False, ""
    elapsed = (now.astimezone(UTC) - last).total_seconds() / 3600.0
    if elapsed < min_hours:
        return True, f"last story published {elapsed:.2f} h ago ({last.isoformat()}); minimum interval is {min_hours:g} h"
    return False, ""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--history", default=str(HISTORY_PATH))
    parser.add_argument("--github-output", default=os.environ.get("GITHUB_OUTPUT", ""))
    parser.add_argument("--force", action="store_true",
                        help="owner-authorized immediate publish (workflow_dispatch publish_now=true)")
    args = parser.parse_args()
    history = json.loads(Path(args.history).read_text(encoding="utf-8")) if Path(args.history).exists() else []
    force = bool(args.force or os.environ.get("PULSE_FORCE", "").strip().lower() in {"1", "true", "yes"})
    result = resolve_pulse(history, force=force)
    print(
        f"[{PRODUCTION_SYSTEM}] due={result['due']} forced={result['forced']} last={result['last_publish_utc'] or 'never'} "
        f"interval={result['interval_minutes']}min target={result['target_utc']} "
        f"({result['target_eastern']} | {result['local_time']} Algiers)"
    )
    if args.github_output:
        with open(args.github_output, "a", encoding="utf-8") as handle:
            for key, value in result.items():
                handle.write(f"{key}={value}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

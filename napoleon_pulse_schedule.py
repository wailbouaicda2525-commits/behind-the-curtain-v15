#!/usr/bin/env python3
"""A rolling publication cadence with a stable pseudo-random 4–5 hour interval.

cron-job.org wakes this workflow periodically. The next target is computed from the
last accepted publication, so repeated wake-ups preserve the same target and cannot
create duplicate schedule slots. The interval varies deterministically between 240
and 300 minutes for each story transition.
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
INTERVAL_MIN_MINUTES = 240        # retained for the legacy interval helper/tests
INTERVAL_MAX_MINUTES = 300
DAILY_POST_COUNT = 5             # approximate rolling cadence: 4–5 hour gaps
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


def _latest_unresolved_claim(claims: list[dict]) -> tuple[dt.datetime | None, str]:
    latest: dt.datetime | None = None
    event_id = ""
    for claim in claims or []:
        if claim.get("status") in {"completed", "released_no_upload"}:
            continue
        stamp = parse_utc(str(claim.get("claimed_at_utc") or ""))
        if stamp and (latest is None or stamp > latest):
            latest = stamp
            event_id = str(claim.get("event_id") or "")
    return latest, event_id


def _quarter_hour(now: dt.datetime) -> dt.datetime:
    """Stable recovery slot for this cron tick after an overdue/unresolved claim."""
    return now.replace(minute=(now.minute // 15) * 15, second=0, microsecond=0)


def resolve_pulse(history: list[dict], now_utc: dt.datetime | None = None, force: bool = False,
                  claims: list[dict] | None = None) -> dict:
    """Resolve one stable target, recovering from overdue claims without reusing them."""
    now = now_utc or dt.datetime.now(UTC)
    now = now.replace(tzinfo=UTC) if now.tzinfo is None else now.astimezone(UTC)
    last, last_id = latest_publish(history)
    last_claim, claim_id = _latest_unresolved_claim(claims or [])
    if force:
        target = now
        kind = "regular"
        publication_key = f"forced-{now.strftime('%Y%m%d-%H%M')}"
    else:
        kind = "random"
        if last_claim and (last is None or last_claim > last):
            anchor_seed = f"claim|{claim_id}|{last_claim.isoformat()}"
            interval = interval_minutes(anchor_seed)
            target = last_claim + dt.timedelta(minutes=interval)
            # A stale lock must not freeze the service forever. Recover at this
            # 15-minute cron tick, with a fresh slot key, while excluding its story.
            if target < now - dt.timedelta(minutes=BUILD_LEAD_MINUTES):
                target = _quarter_hour(now)
        elif last is None:
            target = now
        else:
            target, _interval, _seed = next_target(history)
        publication_key = f"rolling-{target.strftime('%Y%m%d-%H%M')}Z"

    due = force or now >= target - dt.timedelta(minutes=BUILD_LEAD_MINUTES)
    local = target.astimezone(ALGIERS)
    eastern_day = target.astimezone(EASTERN).strftime("%Y%m%d")
    if kind == "random":
        slot = f"pulse-{publication_key}"
    elif force:
        slot = f"pulse-now-{local.strftime('%Y%m%d-%H%M')}"
    else:
        slot = f"pulse-{kind}-{local.strftime('%Y%m%d-%H%M')}"
    return {
        "due": str(due).lower(),
        "forced": str(bool(force)).lower(),
        "kind": kind,
        "publication_key": publication_key,
        "daily_post_count": DAILY_POST_COUNT,
        "last_publish_utc": last.isoformat().replace("+00:00", "Z") if last else "",
        "last_story_id": last_id,
        "target_utc": target.isoformat().replace("+00:00", "Z"),
        "wait_seconds": max(0, int((target - now).total_seconds())),
        "target_local": local.isoformat(),
        "target_eastern": target.astimezone(EASTERN).strftime("%Y-%m-%d %H:%M %Z"),
        "local_date": local.date().isoformat(),
        "local_time": local.strftime("%H:%M"),
        "slot": slot,
        "seed": publication_key,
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
    parser.add_argument("--claims", default="state/napoleon_vvs_publication_claims.json")
    parser.add_argument("--github-output", default=os.environ.get("GITHUB_OUTPUT", ""))
    parser.add_argument("--force", action="store_true",
                        help="owner-authorized immediate publish (workflow_dispatch publish_now=true)")
    args = parser.parse_args()
    history = json.loads(Path(args.history).read_text(encoding="utf-8")) if Path(args.history).exists() else []
    claim_data = json.loads(Path(args.claims).read_text(encoding="utf-8")) if Path(args.claims).exists() else {"claims": []}
    claims = claim_data.get("claims", []) if isinstance(claim_data, dict) else []
    force = bool(args.force or os.environ.get("PULSE_FORCE", "").strip().lower() in {"1", "true", "yes"})
    result = resolve_pulse(history, force=force, claims=claims)
    print(
        f"[{PRODUCTION_SYSTEM}] due={result['due']} forced={result['forced']} last={result['last_publish_utc'] or 'never'} "
        f"kind={result['kind']} key={result['publication_key']} target={result['target_utc']} "
        f"({result['target_eastern']} | {result['local_time']} Algiers)"
    )
    if args.github_output:
        with open(args.github_output, "a", encoding="utf-8") as handle:
            for key, value in result.items():
                handle.write(f"{key}={value}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

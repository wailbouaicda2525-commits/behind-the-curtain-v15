#!/usr/bin/env python3
"""Three daily US prime-time publication slots: Morning, Lunch, and Dinner (America/New_York).

cron-job.org wakes this workflow every 15 minutes. Each Eastern calendar day has three
stable publication slots:
  - Morning (peak_morning): 08:00 America/New_York
  - Lunch   (peak_lunch):   12:30 America/New_York
  - Dinner  (peak_dinner):  18:30 America/New_York

Repeated wake-ups resolve to the exact same slot key (`peak-<meal>-YYYY-MM-DD`) and
cannot create duplicate posts. Any two regular posts are spaced at least four hours apart.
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
PRODUCTION_SYSTEM = "NAPOLEON VVS · US 3X DAILY PULSE"
HISTORY_PATH = Path("state/napoleon_vvs_history.json")
INTERVAL_MIN_MINUTES = 240        # retained for legacy helper compatibility
INTERVAL_MAX_MINUTES = 300
DAILY_POST_COUNT = 3
DAILY_SLOTS: tuple[tuple[str, int, int], ...] = (
    ("morning", 8, 0),            # 08:00 ET (07:00 CT)
    ("lunch", 12, 30),            # 12:30 ET (11:30 CT) — 4.5 h after morning
    ("dinner", 18, 30),           # 18:30 ET (17:30 CT) — 6.0 h after lunch
)
BUILD_LEAD_MINUTES = 25           # start building up to 25 min before the target minute
MIN_PUBLISH_GAP_MINUTES = 240     # minimum 4 h gap between regular stories
SLOT_GRACE_MINUTES = 90           # serve a delayed wake-up while still inside the meal window
WINDOW_MATCH_MINUTES = 120        # legacy/forced post within ±2 h of a meal slot satisfies it
STALE_CLAIM_HOURS = 6             # stale unresolved claims lock their own story, not future days
# The real publication instant is accepted_at_utc (written when TikTok accepted the post).
# release_at_utc is only the generator's nominal queue time and may sit days in the future,
# so it is a fallback for old rows that never recorded accepted_at_utc.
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
    """Deterministic 240..300 minutes helper retained for backward compatibility."""
    digest = hashlib.sha256(seed_text.encode("utf-8")).digest()
    return INTERVAL_MIN_MINUTES + int.from_bytes(digest[:4], "big") % (INTERVAL_MAX_MINUTES - INTERVAL_MIN_MINUTES + 1)


def daily_slots_for_date(day: dt.date) -> list[dict]:
    """Ordered UTC targets for Morning (08:00 ET), Lunch (12:30 ET), and Dinner (18:30 ET) on `day`."""
    slots = []
    for name, hour, minute in DAILY_SLOTS:
        target = dt.datetime.combine(day, dt.time(hour, minute), tzinfo=EASTERN).astimezone(UTC)
        slots.append({
            "name": name,
            "kind": f"peak_{name}",
            "key": f"peak-{name}-{day.isoformat()}",
            "target": target,
        })
    return sorted(slots, key=lambda item: item["target"])


def _match_slot_by_stamp(stamp: dt.datetime) -> str | None:
    local_day = stamp.astimezone(EASTERN).date()
    for offset in (-1, 0, 1):
        for slot in daily_slots_for_date(local_day + dt.timedelta(days=offset)):
            if abs((stamp - slot["target"]).total_seconds()) <= WINDOW_MATCH_MINUTES * 60:
                return slot["key"]
    return None


def _served_slot_keys(history: list[dict], claims: list[dict] | None = None) -> set[str]:
    """Keys of US daily meal slots already published or locked by an active/completed claim."""
    served: set[str] = set()
    for row in history or []:
        if not isinstance(row, dict):
            continue
        pub_key = str(row.get("publication_key") or "").strip()
        if pub_key:
            served.add(pub_key)
        social_slot = str(row.get("social_slot") or "").strip()
        if social_slot.startswith("pulse-"):
            served.add(social_slot[len("pulse-"):])
        for field in TIME_FIELDS:
            stamp = parse_utc(str(row.get(field) or ""))
            if stamp:
                matched = _match_slot_by_stamp(stamp)
                if matched:
                    served.add(matched)
                break

    for claim in claims or []:
        if not isinstance(claim, dict):
            continue
        status = str(claim.get("status") or "")
        if status == "released_no_upload":
            continue
        slot_name = str(claim.get("slot") or "").strip()
        if slot_name.startswith("pulse-"):
            served.add(slot_name[len("pulse-"):])
        if status != "completed":
            stamp = parse_utc(str(claim.get("claimed_at_utc") or ""))
            if stamp:
                matched = _match_slot_by_stamp(stamp)
                if matched:
                    served.add(matched)
    return served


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


def next_target(history: list[dict], claims: list[dict] | None = None) -> tuple[dt.datetime | None, int, str]:
    """(target, gap_minutes, slot_key) for the next unserved US meal slot after the latest publication.

    Returns (None, 0, "") when `history` has no published stories so the watchdog does not
    invent an overdue deadline before the first post.
    """
    last, _last_id = latest_publish(history)
    if last is None:
        return None, 0, ""
    served = _served_slot_keys(history, claims)
    floor = last + dt.timedelta(minutes=MIN_PUBLISH_GAP_MINUTES)
    start_day = last.astimezone(EASTERN).date()
    for offset in range(0, 5):
        for slot in daily_slots_for_date(start_day + dt.timedelta(days=offset)):
            if slot["key"] in served:
                continue
            if slot["target"] <= last:
                continue
            effective = max(slot["target"], floor)
            if effective > slot["target"] + dt.timedelta(minutes=SLOT_GRACE_MINUTES):
                continue
            gap_minutes = max(0, int(round((effective - last).total_seconds() / 60)))
            return effective, gap_minutes, slot["key"]
    fallback = floor
    return fallback, MIN_PUBLISH_GAP_MINUTES, f"deferred-{fallback.strftime('%Y%m%d-%H%M')}Z"


def resolve_pulse(history: list[dict], now_utc: dt.datetime | None = None, force: bool = False,
                  claims: list[dict] | None = None) -> dict:
    """Resolve the next US Morning / Lunch / Dinner target, recovering cleanly from stale locks."""
    now = now_utc or dt.datetime.now(UTC)
    now = now.replace(tzinfo=UTC) if now.tzinfo is None else now.astimezone(UTC)
    last, last_id = latest_publish(history)
    last_claim, _claim_id = _latest_unresolved_claim(claims or [])

    if force:
        target = now
        kind = "regular"
        publication_key = f"forced-{now.strftime('%Y%m%d-%H%M')}"
    else:
        served = _served_slot_keys(history, claims)
        anchor = last
        # A fresh unresolved claim enforces the 4-hour spacing floor; a stale claim (>= 6h)
        # keeps its own story/slot locked without freezing subsequent daily US meal slots.
        if last_claim and (anchor is None or last_claim > anchor):
            if (now - last_claim) < dt.timedelta(hours=STALE_CLAIM_HOURS):
                anchor = last_claim

        floor = anchor + dt.timedelta(minutes=MIN_PUBLISH_GAP_MINUTES) if anchor else None
        today_et = now.astimezone(EASTERN).date()
        selected: dict | None = None
        for offset in (-1, 0, 1, 2, 3):
            for candidate in daily_slots_for_date(today_et + dt.timedelta(days=offset)):
                if candidate["key"] in served:
                    continue
                effective = max(candidate["target"], floor) if floor else candidate["target"]
                if effective > candidate["target"] + dt.timedelta(minutes=SLOT_GRACE_MINUTES):
                    continue
                if effective < now - dt.timedelta(minutes=SLOT_GRACE_MINUTES):
                    continue
                selected = {**candidate, "target": effective}
                break
            if selected is not None:
                break

        if selected is None:
            target = floor if (floor and floor > now) else now + dt.timedelta(hours=1)
            kind = "peak_morning"
            publication_key = f"deferred-{target.strftime('%Y%m%d-%H%M')}Z"
        else:
            target = selected["target"]
            kind = selected["kind"]
            publication_key = selected["key"]

    due = force or now >= target - dt.timedelta(minutes=BUILD_LEAD_MINUTES)
    local = target.astimezone(ALGIERS)
    if force:
        slot = f"pulse-now-{local.strftime('%Y%m%d-%H%M')}"
    else:
        slot = f"pulse-{publication_key}"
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

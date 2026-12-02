#!/usr/bin/env python3
"""Six daily publication slots: four deterministic-random times plus noon and dinner ET.

cron-job.org wakes this workflow every 15 minutes. Two daily slots are fixed at
12:00 and 18:00 America/New_York; four more are chosen randomly but deterministically
for each Eastern calendar date. All six are spaced at least three hours apart. If an
unexpected delay would violate that floor, a peak slot gets priority over a random
slot. Every daily slot has a stable key and can publish at most once.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import random
from pathlib import Path
from zoneinfo import ZoneInfo

UTC = dt.timezone.utc
ALGIERS = ZoneInfo("Africa/Algiers")
EASTERN = ZoneInfo("America/New_York")
PRODUCTION_SYSTEM = "NAPOLEON VVS · ENDLESS PULSE"
HISTORY_PATH = Path("state/napoleon_vvs_history.json")
INTERVAL_MIN_MINUTES = 240        # retained for the legacy interval helper/tests
INTERVAL_MAX_MINUTES = 300
DAILY_POST_COUNT = 6
DAILY_RANDOM_COUNT = 4
BUILD_LEAD_MINUTES = 25           # start building this long before the target
MIN_PUBLISH_GAP_MINUTES = 180    # owner-approved minimum between any two stories
PEAK_GRACE_MINUTES = 90          # recover a missed wake-up while the meal window is still relevant
PEAK_WINDOWS = (("lunch", 12), ("dinner", 18))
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


def _daily_events(day: dt.date) -> list[dict]:
    """Build six stable daily targets: four pseudo-random slots and two US meal peaks."""
    fixed = [(12 * 60, "peak_lunch", f"peak-lunch-{day.isoformat()}"),
             (18 * 60, "peak_dinner", f"peak-dinner-{day.isoformat()}")]
    seed = int(hashlib.sha256(f"napoleon-vvs-daily-slots|{day.isoformat()}".encode()).hexdigest()[:16], 16)
    rng = random.Random(seed)
    candidates = list(range(0, 24 * 60, 15))

    def spaced(minutes: list[int]) -> bool:
        values = sorted(minutes)
        targets = [dt.datetime.combine(day, dt.time(value // 60, value % 60), tzinfo=EASTERN).astimezone(UTC)
                   for value in values]
        gaps = [(later - earlier).total_seconds() / 60 for earlier, later in zip(targets, targets[1:])]
        next_day_first = dt.datetime.combine(day + dt.timedelta(days=1),
                                             dt.time(values[0] // 60, values[0] % 60),
                                             tzinfo=EASTERN).astimezone(UTC)
        gaps.append((next_day_first - targets[-1]).total_seconds() / 60)
        return min(gaps) >= MIN_PUBLISH_GAP_MINUTES

    chosen: list[int] | None = None
    for _ in range(12000):
        sample = rng.sample(candidates, DAILY_RANDOM_COUNT)
        if spaced(sample + [minute for minute, _kind, _key in fixed]):
            chosen = sorted(sample)
            break
    if chosen is None:  # deterministic valid fallback; normal dates find a random set above
        chosen = [0, 240, 480, 1260]

    events = [{"minute": minute, "kind": kind, "key": key}
              for minute, kind, key in fixed]
    for index, minute in enumerate(chosen, 1):
        events.append({"minute": minute, "kind": "random", "key": f"daily-random-{day.isoformat()}-{index}"})
    for event in events:
        hour, minute = divmod(event.pop("minute"), 60)
        event["target"] = dt.datetime.combine(day, dt.time(hour, minute), tzinfo=EASTERN).astimezone(UTC)
    return sorted(events, key=lambda event: event["target"])


def _daily_events_for_now(now: dt.datetime, history: list[dict]) -> list[dict]:
    """Upcoming unserved events today/tomorrow, including legacy peak receipts."""
    served = {str(row.get("publication_key") or "") for row in history or []}
    # A legacy post already near lunch/dinner satisfies that date's peak slot.
    for row in history or []:
        stamp = parse_utc(str(row.get("accepted_at_utc") or row.get("release_at_utc") or ""))
        if not stamp:
            continue
        local_stamp = stamp.astimezone(EASTERN)
        minute_of_day = local_stamp.hour * 60 + local_stamp.minute
        for name, hour in PEAK_WINDOWS:
            if abs(minute_of_day - hour * 60) <= 60:
                served.add(f"peak-{name}-{local_stamp.date().isoformat()}")

    local_today = now.astimezone(EASTERN).date()
    events: list[dict] = []
    for offset in range(3):
        day = local_today + dt.timedelta(days=offset)
        for event in _daily_events(day):
            if event["key"] in served:
                continue
            if event["target"] < now - dt.timedelta(minutes=PEAK_GRACE_MINUTES):
                continue
            events.append(event)
    return sorted(events, key=lambda event: event["target"])


def resolve_pulse(history: list[dict], now_utc: dt.datetime | None = None, force: bool = False) -> dict:
    """Pick the next one of six daily targets, preserving a strict three-hour floor."""
    now = now_utc or dt.datetime.now(UTC)
    now = now.replace(tzinfo=UTC) if now.tzinfo is None else now.astimezone(UTC)
    last, last_id = latest_publish(history)
    if force:
        target = now
        kind = "regular"
        publication_key = f"forced-{now.strftime('%Y%m%d-%H%M')}"
    else:
        events = _daily_events_for_now(now, history)
        if last is not None:
            floor = last + dt.timedelta(minutes=MIN_PUBLISH_GAP_MINUTES)
            adjusted = []
            for event in events:
                target_candidate = max(event["target"], floor)
                if target_candidate <= event["target"] + dt.timedelta(minutes=PEAK_GRACE_MINUTES):
                    adjusted.append({**event, "target": target_candidate})
            events = sorted(adjusted, key=lambda event: event["target"])
        if not events:
            # This is defensive; today/tomorrow always has candidates unless every slot was served.
            target = now + dt.timedelta(hours=1)
            kind = "random"
            publication_key = f"deferred-{now.strftime('%Y%m%d-%H%M')}"
        else:
            selected = events[0]
            peaks = [event for event in events if event["kind"].startswith("peak_")]
            if selected["kind"] == "random" and peaks:
                peak = peaks[0]
                if dt.timedelta(0) <= peak["target"] - selected["target"] < dt.timedelta(minutes=MIN_PUBLISH_GAP_MINUTES):
                    selected = peak
            target = selected["target"]
            kind = selected["kind"]
            publication_key = selected["key"]

    due = force or now >= target - dt.timedelta(minutes=BUILD_LEAD_MINUTES)
    local = target.astimezone(ALGIERS)
    eastern_day = target.astimezone(EASTERN).strftime("%Y%m%d")
    if kind.startswith("peak_"):
        slot = f"pulse-{kind.replace('_', '-')}-{eastern_day}"
    elif kind == "random":
        slot = f"pulse-random-{publication_key.rsplit('-', 1)[-1]}-{eastern_day}"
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
    parser.add_argument("--github-output", default=os.environ.get("GITHUB_OUTPUT", ""))
    parser.add_argument("--force", action="store_true",
                        help="owner-authorized immediate publish (workflow_dispatch publish_now=true)")
    args = parser.parse_args()
    history = json.loads(Path(args.history).read_text(encoding="utf-8")) if Path(args.history).exists() else []
    force = bool(args.force or os.environ.get("PULSE_FORCE", "").strip().lower() in {"1", "true", "yes"})
    result = resolve_pulse(history, force=force)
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

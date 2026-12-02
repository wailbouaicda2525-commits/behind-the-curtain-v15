#!/usr/bin/env python3
"""Alert if the BTC endless-pulse publication is materially overdue."""
from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path

from napoleon_pulse_schedule import UTC, parse_utc, next_target, latest_publish

GRACE_MINUTES = 60


def inspect(history: list[dict], now: dt.datetime | None = None) -> dict:
    now = now or dt.datetime.now(UTC)
    if now.tzinfo is None:
        now = now.replace(tzinfo=UTC)
    now = now.astimezone(UTC)
    target, interval, _ = next_target(history)
    last, last_id = latest_publish(history)
    deadline = target + dt.timedelta(minutes=GRACE_MINUTES) if target else None
    overdue = bool(deadline and now >= deadline)
    return {
        "overdue": overdue,
        "last_publish_utc": last.isoformat().replace("+00:00", "Z") if last else "",
        "last_story_id": last_id,
        "interval_minutes": interval,
        "target_utc": target.isoformat().replace("+00:00", "Z") if target else "",
        "alert_after_utc": deadline.isoformat().replace("+00:00", "Z") if deadline else "",
        "checked_at_utc": now.isoformat().replace("+00:00", "Z"),
        "grace_minutes": GRACE_MINUTES,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--history", default="state/napoleon_vvs_history.json")
    args = parser.parse_args()
    history_path = Path(args.history)
    history = json.loads(history_path.read_text(encoding="utf-8")) if history_path.exists() else []
    result = inspect(history)
    print(json.dumps(result, ensure_ascii=False))
    print(f"::notice title=BTC PUBLISH WATCHDOG::overdue={str(result['overdue']).lower()} "
          f"target={result['target_utc']} alert_after={result['alert_after_utc']}")
    with open(__import__('os').environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
        for key, value in result.items():
            out.write(f"{key}={str(value).lower() if isinstance(value, bool) else value}\n")


if __name__ == "__main__":
    main()

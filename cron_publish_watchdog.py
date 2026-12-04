#!/usr/bin/env python3
"""Monitor BTC publication cadence, required platform receipts, and latest pulse run."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
from pathlib import Path

from napoleon_pulse_schedule import UTC, next_target, latest_publish
from pulse_publication_claim import stale_claims

GRACE_MINUTES = 30
SUCCESS = {
    "tiktok": {"sent", "published"},
    "facebook_reels": {"published"},
    "youtube_shorts": {"published"},
}


def inspect(history: list[dict], now: dt.datetime | None = None, latest_run: dict | None = None,
            claims: list[dict] | None = None) -> dict:
    now = now or dt.datetime.now(UTC)
    if now.tzinfo is None:
        now = now.replace(tzinfo=UTC)
    now = now.astimezone(UTC)
    target, interval, _ = next_target(history, claims=claims)
    last, last_id = latest_publish(history)
    deadline = target + dt.timedelta(minutes=GRACE_MINUTES) if target else None
    overdue = bool(deadline and now >= deadline)

    dated = []
    for row in history or []:
        stamp = row.get("accepted_at_utc") or row.get("release_at_utc")
        if not stamp:
            continue
        try:
            parsed = dt.datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
            parsed = parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)
        except ValueError:
            continue
        dated.append((parsed, row))
    latest_row = max(dated, key=lambda pair: pair[0])[1] if dated else {}
    expected = set(latest_row.get("platforms") or ())
    platform_failures = []
    status_fields = {"tiktok": "tiktok_status", "facebook_reels": "facebook_status", "youtube_shorts": "youtube_status"}
    for platform in sorted(expected & SUCCESS.keys()):
        status = str(latest_row.get(status_fields[platform]) or "missing")
        if status not in SUCCESS[platform]:
            platform_failures.append(f"{platform}={status}")

    if isinstance(latest_run, list):
        latest_run = latest_run[0] if latest_run else None
    failed_run = False
    run_summary = ""
    if isinstance(latest_run, dict) and latest_run:
        run_status = str(latest_run.get("status") or "")
        conclusion = str(latest_run.get("conclusion") or "")
        # Do not report a transient in-progress run; alert when the newest completed pulse failed.
        failed_run = run_status == "completed" and conclusion not in {"success", ""}
        run_summary = f"run {latest_run.get('databaseId','?')} {run_status}/{conclusion} {latest_run.get('url','')}".strip()

    stale = stale_claims(claims or [], now)
    ambiguous = [row for row in (claims or []) if isinstance(row, dict) and row.get("status") == "ambiguous"]
    reasons = []
    if stale:
        reasons.append("stale publication lock(s) awaiting owner review: " +
                       ", ".join(f"{row.get('event_id')} ({row['age_hours']}h)" for row in stale))
    if ambiguous:
        reasons.append("ambiguous publication claim(s) awaiting owner review: " +
                       ", ".join(str(row.get("event_id") or row.get("slot")) for row in ambiguous))
    if overdue:
        reasons.append("publication overdue")
    if platform_failures:
        reasons.append("latest story missing platform success: " + ", ".join(platform_failures))
    if failed_run:
        reasons.append("latest pulse workflow failed: " + run_summary)
    alert = bool(reasons)
    return {
        "alert": alert,
        "overdue": overdue,
        "platform_issue": bool(platform_failures),
        "platform_failures": ", ".join(platform_failures),
        "pulse_run_issue": failed_run,
        "pulse_run_summary": run_summary,
        "alert_reason": "; ".join(reasons),
        "stale_lock_count": len(stale),
        "stale_locks": ", ".join(str(row.get("event_id")) for row in stale),
        "ambiguous_lock_count": len(ambiguous),
        "ambiguous_locks": ", ".join(str(row.get("event_id") or row.get("slot")) for row in ambiguous),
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
    parser.add_argument("--claims", default="state/napoleon_vvs_publication_claims.json")
    args = parser.parse_args()
    history_path = Path(args.history)
    history = json.loads(history_path.read_text(encoding="utf-8")) if history_path.exists() else []
    claims_path = Path(args.claims)
    claims: list[dict] = []
    if claims_path.exists():
        try:
            data = json.loads(claims_path.read_text(encoding="utf-8"))
            claims = data.get("claims", []) if isinstance(data, dict) else []
        except (OSError, json.JSONDecodeError):
            claims = []
    raw_run = os.environ.get("LATEST_PULSE_RUN", "").strip()
    latest_run = json.loads(raw_run) if raw_run else None
    result = inspect(history, latest_run=latest_run, claims=claims)
    print(json.dumps(result, ensure_ascii=False))
    print(f"::notice title=BTC PUBLISH WATCHDOG::alert={str(result['alert']).lower()} "
          f"reason={result['alert_reason'] or 'healthy'} target={result['target_utc']}")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
        for key, value in result.items():
            out.write(f"{key}={str(value).lower() if isinstance(value, bool) else value}\n")


if __name__ == "__main__":
    main()

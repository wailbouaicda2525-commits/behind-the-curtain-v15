#!/usr/bin/env python3
"""Fail-closed, durable idempotency claims for one BTC publishing slot/story.

A claim is committed before any platform upload. It is finalized only from a receipt
for the exact same slot. If the result is ambiguous, automatic retries are blocked.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
from pathlib import Path
from typing import Any

UTC = dt.timezone.utc
DEFAULT_STATE = Path("state/napoleon_vvs_publication_claims.json")
SUCCESS = {
    "tiktok": ("tiktok_status", {"sent", "published"}),
    "facebook_reels": ("facebook_status", {"published"}),
    "youtube_shorts": ("youtube_status", {"published"}),
}


def _now() -> str:
    return dt.datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"version": 1, "claims": []}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("claims"), list):
        raise RuntimeError(f"Invalid publication claim file: {path}")
    return data


def _write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def claim_slot(slot: str, plan_path: Path, run_id: str, attempt: str = "1",
               state_path: Path = DEFAULT_STATE) -> dict[str, Any]:
    slot = str(slot or "").strip()
    if not slot:
        raise RuntimeError("Refusing to claim an empty publishing slot")
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    item = plan.get("item") or {}
    entry = item.get("history_entry") or {}
    event_id = str(entry.get("id") or "").strip()
    if not event_id:
        raise RuntimeError("Refusing to claim a plan without a stable story id")

    data = _read(state_path)
    collisions = [row for row in data["claims"]
                  if row.get("status") != "released_no_upload"
                  and (row.get("slot") == slot or (event_id and row.get("event_id") == event_id))]
    if collisions:
        prior = collisions[-1]
        raise RuntimeError(
            f"Duplicate publish blocked: slot/story already claimed "
            f"(slot={prior.get('slot')}, story={prior.get('event_id')}, status={prior.get('status')}). "
            "Verify all platforms before manually resolving the claim."
        )

    row = {
        "slot": slot,
        "event_id": event_id,
        "story_title": str(item.get("title") or entry.get("title") or ""),
        "status": "claimed",
        "claimed_at_utc": _now(),
        "run_id": str(run_id or ""),
        "run_attempt": str(attempt or "1"),
        "resolution_note": "A platform request may have been accepted; automatic same-slot retry is blocked until a matching receipt is saved.",
    }
    data["claims"].append(row)
    # Keep a bounded audit trail; never prune unresolved claims.
    unresolved = [claim for claim in data["claims"] if claim.get("status") != "completed"]
    completed = [claim for claim in data["claims"] if claim.get("status") == "completed"][-200:]
    data["claims"] = unresolved + completed
    data["version"] = 1
    _write(state_path, data)
    return row


def finalize_claim(slot: str, receipt_path: Path, state_path: Path = DEFAULT_STATE) -> dict[str, Any]:
    data = _read(state_path)
    matches = [row for row in data["claims"] if row.get("slot") == slot]
    if not matches:
        return {"updated": False, "reason": "no matching durable claim"}
    claim = matches[-1]
    if claim.get("status") != "claimed":
        return {"updated": False, "reason": f"claim already {claim.get('status')}"}
    if not receipt_path.exists():
        return {"updated": False, "reason": "publisher receipt missing; keep claim locked"}
    try:
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {"updated": False, "reason": f"publisher receipt unreadable ({type(exc).__name__}); keep claim locked"}
    if not isinstance(receipt, dict):
        return {"updated": False, "reason": "publisher receipt is not an object; keep claim locked"}
    if str(receipt.get("social_slot") or "") != str(slot) or str(receipt.get("event_id") or "") != str(claim.get("event_id") or ""):
        return {"updated": False, "reason": "receipt does not match this slot/story; keep claim locked"}

    channel = str(receipt.get("tiktok_channel") or "")
    if channel == "secondary":
        platforms = ["tiktok"]
    elif not channel:  # owner-directed Facebook/YouTube-only run
        platforms = ["facebook_reels", "youtube_shorts"]
    else:
        # The receipt's `platforms` list is appended to only after a success, so it
        # cannot define what was requested on a partial failure. Use the routed mode.
        platforms = ["tiktok", "facebook_reels", "youtube_shorts"]
    failures = []
    for platform in platforms:
        if platform not in SUCCESS:
            failures.append(f"{platform}=unknown_platform")
            continue
        field, allowed = SUCCESS[platform]
        status = str(receipt.get(field) or "missing").lower()
        if status not in allowed:
            failures.append(f"{platform}={status}")
    youtube_receipt = receipt.get("youtube_short")
    if not isinstance(youtube_receipt, dict):
        youtube_receipt = {}
    post_ids = {
        "tiktok": receipt.get("buffer_post_id"),
        "facebook_reels": receipt.get("facebook_reel_id"),
        "youtube_shorts": youtube_receipt.get("youtube_video_id"),
    }
    claim["platform_post_ids"] = {platform: post_ids.get(platform) for platform in platforms}
    claim["finalized_at_utc"] = _now()
    claim["status"] = "completed" if platforms and not failures else "ambiguous"
    claim["platform_failures"] = failures
    claim["resolution_note"] = (
        "All requested platform receipts match; same story/slot cannot be claimed again."
        if claim["status"] == "completed" else
        "At least one platform outcome is missing/failed; same story/slot remains blocked pending owner review."
    )
    _write(state_path, data)
    return {"updated": True, "status": claim["status"], "platform_failures": failures,
            "slot": slot, "event_id": claim.get("event_id")}


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    claim_parser = sub.add_parser("claim")
    claim_parser.add_argument("--slot", required=True)
    claim_parser.add_argument("--plan", type=Path, required=True)
    claim_parser.add_argument("--run-id", default="")
    claim_parser.add_argument("--attempt", default="1")
    claim_parser.add_argument("--state", type=Path, default=DEFAULT_STATE)
    finalize_parser = sub.add_parser("finalize")
    finalize_parser.add_argument("--slot", required=True)
    finalize_parser.add_argument("--receipt", type=Path, required=True)
    finalize_parser.add_argument("--state", type=Path, default=DEFAULT_STATE)
    exclusions_parser = sub.add_parser("export-exclusions")
    exclusions_parser.add_argument("--output", type=Path, required=True)
    exclusions_parser.add_argument("--state", type=Path, default=DEFAULT_STATE)
    args = parser.parse_args()

    if args.command == "export-exclusions":
        data = _read(args.state)
        excluded = sorted({str(row.get("event_id") or "").strip()
                           for row in data["claims"] if str(row.get("event_id") or "").strip()})
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps([{"id": event_id} for event_id in excluded], indent=2) + "\n",
                               encoding="utf-8")
        print(json.dumps({"excluded_story_count": len(excluded)}, ensure_ascii=False))
    elif args.command == "claim":
        try:
            result = claim_slot(args.slot, args.plan, args.run_id, args.attempt, args.state)
            claimed = True
        except RuntimeError as exc:
            if not str(exc).startswith("Duplicate publish blocked:"):
                raise
            # Expected when the API cron wakes the workflow again for the same
            # unresolved slot. Keep the durable lock, but treat it as a safe no-op.
            result = {"claimed": False, "reason": str(exc)}
            claimed = False
        out = os.environ.get("GITHUB_OUTPUT")
        if out:
            with open(out, "a", encoding="utf-8") as handle:
                handle.write(f"claimed={str(claimed).lower()}\n")
                if not claimed:
                    handle.write("claim_reason=duplicate_slot_or_story\n")
        print(json.dumps(result, ensure_ascii=False))
    else:
        result = finalize_claim(args.slot, args.receipt, args.state)
        print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()

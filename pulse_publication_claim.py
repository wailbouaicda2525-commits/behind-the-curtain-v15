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
# A state file that still carries a half-finished merge is never trustworthy: the
# lock may be missing or duplicated, so nothing may publish until it is resolved.
CONFLICT_MARKERS = ("<<<<<<< ", ">>>>>>> ", "\n=======\n")
# Completed/released rows are an audit trail; keep a bounded window of them.
COMPLETED_HISTORY_LIMIT = 200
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
    raw = path.read_text(encoding="utf-8")
    if any(marker in raw for marker in CONFLICT_MARKERS):
        raise RuntimeError(
            f"Publication claim file has unresolved merge conflict markers: {path}. "
            "Resolve the file by hand; nothing may publish until the lock is readable."
        )
    data = json.loads(raw)
    if not isinstance(data, dict) or not isinstance(data.get("claims"), list):
        raise RuntimeError(f"Invalid publication claim file: {path}")
    return data


def _write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def _claim_identity(row: dict[str, Any]) -> tuple[str, str]:
    """(slot, event_id) for a claim row — the pair that must be unique across the file."""
    return str(row.get("slot") or "").strip(), str(row.get("event_id") or "").strip()


def _unresolved_count(rows: list[dict[str, Any]]) -> int:
    return sum(1 for row in rows if not _superseded(row))


def _superseded(row: dict[str, Any]) -> bool:
    """Completed/released rows are audit trail, never an active lock."""
    return str(row.get("status") or "") in {"completed", "released_no_upload"}


def merge_claims(local: dict[str, Any], remote: dict[str, Any]) -> dict[str, Any]:
    """Union two claim files by (slot, story) without losing a lock or duplicating a story.

    Git's line merge cannot do this safely: both sides insert rows at the same spot of
    the same JSON object, and a conflicting rewrite leaves the file unparseable between
    the publisher and the finalizer.  The newest state for each identity wins, so a
    durable claim is never dropped and a story can never be claimed twice.
    """
    rows: dict[tuple[str, str], dict[str, Any]] = {}
    order: list[tuple[str, str]] = []
    for source in (remote, local):                      # local last: the run's own facts win
        for row in source.get("claims") or []:
            if not isinstance(row, dict):
                continue
            identity = _claim_identity(row)
            if not all(identity):
                continue
            if identity not in rows:
                order.append(identity)
            rows[identity] = row
    # Never reorder: an existing row must keep its line, or every merge would rewrite
    # finished claims and collide with whatever the other run committed. Only the
    # oldest superseded rows are dropped, and only once the history is over budget.
    merged = [rows[identity] for identity in order]
    excess = len(merged) - max(COMPLETED_HISTORY_LIMIT, _unresolved_count(merged))
    if excess > 0:
        dropped = 0
        bounded: list[dict[str, Any]] = []
        for row in merged:
            if dropped < excess and _superseded(row):
                dropped += 1
                continue
            bounded.append(row)
        merged = bounded
    return {"version": 1, "claims": merged}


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
    # Append-only ordering: new rows never displace existing ones, so a concurrent
    # publish's commit can be rebased onto this file without a textual conflict.
    data["version"] = 1
    _write(state_path, data)
    return row


def finalize_claim(slot: str, receipt_path: Path, state_path: Path = DEFAULT_STATE,
                   remote_state_path: Path | None = None) -> dict[str, Any]:
    """Fold a publisher receipt into the durable claim.

    ``remote_state_path`` is the file as it exists on origin/main at finalize time.
    The local file can be stale (the publisher waits minutes-to-hours between claiming
    and publishing) or temporarily unreadable after a rebase, so the remote copy is
    merged in first: a claim that another wake-up already finalized is then reported
    exactly once instead of raising.
    """
    remote = {"version": 1, "claims": []}
    remote_error = ""
    if remote_state_path is not None and remote_state_path.exists():
        try:
            remote = _read(remote_state_path)
        except (OSError, RuntimeError, json.JSONDecodeError) as exc:
            remote_error = f"remote claim file unreadable ({type(exc).__name__}); using local copy"
    local = {"version": 1, "claims": []}
    local_error = ""
    if state_path.exists():
        try:
            local = _read(state_path)
        except (OSError, RuntimeError, json.JSONDecodeError) as exc:
            local_error = f"local claim file unreadable ({type(exc).__name__}); using remote copy"
    if local_error and remote_error:
        return {"updated": False, "reason": f"{local_error}; {remote_error}; keep claim locked"}
    data = merge_claims(local, remote)

    matches = [row for row in data["claims"] if row.get("slot") == slot]
    if not matches:
        return {"updated": False, "reason": "no matching durable claim"}
    claim = matches[-1]
    if claim.get("status") != "claimed":
        # Already finalized by another run: persist the merged view, change nothing.
        _write(state_path, data)
        return {"updated": False, "reason": f"claim already {claim.get('status')}",
                "status": claim.get("status"), "slot": slot, "event_id": claim.get("event_id")}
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
    finalize_parser.add_argument("--remote-state", type=Path, default=None,
                                 help="the same file as fetched from origin/main (merged before finalizing)")
    merge_parser = sub.add_parser("merge")
    merge_parser.add_argument("--remote-state", type=Path, required=True)
    merge_parser.add_argument("--state", type=Path, default=DEFAULT_STATE)
    exclusions_parser = sub.add_parser("export-exclusions")
    exclusions_parser.add_argument("--output", type=Path, required=True)
    exclusions_parser.add_argument("--state", type=Path, default=DEFAULT_STATE)
    args = parser.parse_args()

    if args.command == "export-exclusions":
        try:
            data = _read(args.state)
        except (RuntimeError, json.JSONDecodeError) as exc:
            # Never generate a story from a corrupt lock: without the exclusion list a
            # story that already shipped could be produced and published again.
            print(json.dumps({"excluded_story_count": 0, "error": str(exc)[:500]}, ensure_ascii=False))
            raise SystemExit(1)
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
    elif args.command == "merge":
        local = {"version": 1, "claims": []}
        if args.state.exists():
            local = _read(args.state)
        remote = _read(args.remote_state) if args.remote_state.exists() else {"version": 1, "claims": []}
        merged = merge_claims(local, remote)
        _write(args.state, merged)
        unresolved = [row for row in merged["claims"] if not _superseded(row)]
        print(json.dumps({"merged_claims": len(merged["claims"]), "unresolved": len(unresolved),
                          "identities": [row.get("slot") for row in unresolved]}, ensure_ascii=False))
    else:
        result = finalize_claim(args.slot, args.receipt, args.state, args.remote_state)
        print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()

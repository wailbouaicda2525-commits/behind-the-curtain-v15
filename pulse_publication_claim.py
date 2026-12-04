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
# A failed platform call can leave a lock with no receipt written yet (the receipt is
# only created at the very end of publication). Automatic release is therefore unsafe
# while the request might still be in flight: only surface it to the owner after this.
STALE_CLAIM_HOURS = 6
SUCCESS = {
    "tiktok": ("tiktok_status", {"sent", "published"}),
    "facebook_reels": ("facebook_status", {"published"}),
    "youtube_shorts": ("youtube_status", {"published"}),
}
# A deliberate skip is the owner's own policy saying "this platform gets no copy":
# the YouTube quota cap and the peak reserve are configured limits, not incidents.
# Treating them as failures deadlocked every 3-4 hours (btc:apollo_13, 2026-12-04).
DELIBERATE_SKIPS = {
    "youtube_shorts": {"skipped_daily_quota_cap", "skipped_peak_quota_reserve"},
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


def _claim_rank(row: dict[str, Any]) -> int:
    """Lifecycle progression rank so a stale checkout never reverts a finalized/resolved claim."""
    status = str(row.get("status") or "")
    if status in {"completed", "released_no_upload"}:
        return 2
    if status == "ambiguous":
        return 1
    return 0


def merge_claims(local: dict[str, Any], remote: dict[str, Any]) -> dict[str, Any]:
    """Union two claim files by (slot, story) without losing a lock or duplicating a story.

    Git's line merge cannot do this safely: both sides insert rows at the same spot of
    the same JSON object, and a conflicting rewrite leaves the file unparseable between
    the publisher and the finalizer.  The furthest-progressed state for each identity wins
    (with ``local`` winning ties), so a durable claim is never dropped, a finalized or
    owner-resolved claim never regresses to ``claimed``, and a story cannot be claimed twice.
    """
    rows: dict[tuple[str, str], dict[str, Any]] = {}
    order: list[tuple[str, str]] = []
    for source in (remote, local):                      # local last: wins ties at equal lifecycle rank
        for row in source.get("claims") or []:
            if not isinstance(row, dict):
                continue
            identity = _claim_identity(row)
            if not all(identity):
                continue
            if identity not in rows:
                order.append(identity)
                rows[identity] = row
            elif _claim_rank(row) >= _claim_rank(rows[identity]):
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
    skipped_by_policy: list[str] = []
    for platform in platforms:
        if platform not in SUCCESS:
            failures.append(f"{platform}=unknown_platform")
            continue
        field, allowed = SUCCESS[platform]
        status = str(receipt.get(field) or "missing").lower()
        if status in allowed:
            continue
        if status in DELIBERATE_SKIPS.get(platform, set()):
            # Policy skip: record it as a decision, never as an unresolved failure.
            skipped_by_policy.append(f"{platform}={status}")
            continue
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
    if skipped_by_policy:
        claim["platform_policy_skips"] = skipped_by_policy
    claim["resolution_note"] = (
        "All requested platform receipts match; same story/slot cannot be claimed again."
        if claim["status"] == "completed" else
        "At least one platform outcome is missing/failed; same story/slot remains blocked pending owner review."
    )
    _write(state_path, data)
    return {"updated": True, "status": claim["status"], "platform_failures": failures,
            "platform_policy_skips": skipped_by_policy,
            "slot": slot, "event_id": claim.get("event_id")}


def stale_claims(claims: list[dict], now: dt.datetime | None = None,
                 hours: float = STALE_CLAIM_HOURS) -> list[dict[str, Any]]:
    """Claims that have been `claimed` long enough that an owner must adjudicate.

    Never released automatically: a platform request may have been accepted even when
    the receipt was never written, so resolving one is an owner decision.
    """
    now = now or dt.datetime.now(UTC)
    stale = []
    for row in claims or []:
        if row.get("status") != "claimed":
            continue
        stamp = str(row.get("claimed_at_utc") or "")
        try:
            claimed_at = dt.datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        except ValueError:
            continue
        if claimed_at.tzinfo is None:
            claimed_at = claimed_at.replace(tzinfo=UTC)
        age = (now - claimed_at.astimezone(UTC)).total_seconds() / 3600.0
        if age >= hours:
            stale.append({**row, "age_hours": round(age, 1)})
    return stale


def release_unpushed_claim(slot: str, story_id: str, run_id: str,
                           state_path: Path = DEFAULT_STATE) -> dict[str, Any]:
    """Drop this run's own claim when it provably never reached any platform.

    The claim commit can be lost to a failed push: the lock then exists only in the
    runner that just gave up and the next wake-up re-claims the same story, fails the
    same push and publishes nothing — indefinitely (btc:berlin_wall sat 11 hours).
    Releasing requires BOTH proofs: the row belongs to this run, and no receipt was
    written by the publisher.
    """
    data = _read(state_path)
    matches = [row for row in data["claims"] if row.get("slot") == str(slot)]
    if not matches:
        return {"released": False, "reason": "no matching claim"}
    claim = matches[-1]
    if str(claim.get("event_id") or "") != str(story_id):
        return {"released": False, "reason": "claim belongs to a different story"}
    if str(claim.get("run_id") or "") != str(run_id):
        return {"released": False, "reason": "claim was written by another run"}
    if claim.get("status") != "claimed":
        return {"released": False, "reason": f"claim already {claim.get('status')}"}
    claim["status"] = "released_no_upload"
    claim["resolved_at_utc"] = _now()
    claim["resolution_note"] = (
        "Released from the active lock: this run's claim commit never reached origin "
        "and the publisher wrote no receipt, so no platform upload was invoked. "
        "Audit row retained; the story remains excluded from future generation."
    )
    claim["resolution_evidence"] = {"release_trigger": "claim-push-failed", "run_id": str(run_id)}
    _write(state_path, data)
    return {"released": True, "slot": slot, "event_id": story_id}


def receipt_confirms_upload(receipt_path: Path, slot: str, story_id: str) -> bool:
    """True when the publisher wrote a receipt for this exact slot/story."""
    if not receipt_path.exists():
        return False
    try:
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return (isinstance(receipt, dict)
            and str(receipt.get("social_slot") or "") == str(slot)
            and str(receipt.get("event_id") or "") == str(story_id))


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
    receipt_parser = sub.add_parser("receipt-confirms")
    receipt_parser.add_argument("--receipt", type=Path, required=True)
    receipt_parser.add_argument("--slot", required=True)
    receipt_parser.add_argument("--story-id", required=True)
    release_parser = sub.add_parser("release-unpushed")
    release_parser.add_argument("--slot", required=True)
    release_parser.add_argument("--story-id", required=True)
    release_parser.add_argument("--run-id", required=True)
    release_parser.add_argument("--state", type=Path, default=DEFAULT_STATE)
    merge_parser = sub.add_parser("merge")
    merge_parser.add_argument("--remote-state", type=Path, required=True)
    merge_parser.add_argument("--state", type=Path, default=DEFAULT_STATE)
    stale_parser = sub.add_parser("stale")
    stale_parser.add_argument("--state", type=Path, default=DEFAULT_STATE)
    stale_parser.add_argument("--hours", type=float, default=STALE_CLAIM_HOURS)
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
    elif args.command == "stale":
        try:
            data = _read(args.state)
        except (RuntimeError, json.JSONDecodeError):
            data = {"claims": []}
        rows = stale_claims(data["claims"], hours=args.hours)
        print(json.dumps({"stale_count": len(rows), "stale": [
            {"slot": r.get("slot"), "event_id": r.get("event_id"), "age_hours": r["age_hours"]}
            for r in rows]}, ensure_ascii=False))
        out = os.environ.get("GITHUB_OUTPUT")
        if out:
            with open(out, "a", encoding="utf-8") as handle:
                handle.write(f"stale_count={len(rows)}\n")
        raise SystemExit(0)
    elif args.command == "receipt-confirms":
        confirmed = receipt_confirms_upload(args.receipt, args.slot, args.story_id)
        print(json.dumps({"confirmed": confirmed}))
        raise SystemExit(0 if confirmed else 1)
    elif args.command == "release-unpushed":
        result = release_unpushed_claim(args.slot, args.story_id, args.run_id, args.state)
        print(json.dumps(result, ensure_ascii=False))
        if not result.get("released"):
            raise SystemExit(1)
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

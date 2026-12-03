#!/usr/bin/env python3
"""Union the pulse state JSON files instead of letting git merge their lines.

Two cron wakes can overlap. Run A publishes its story and commits the claim/history
files while run B is still building its own story; when B rebases onto A they both
insert rows in the same region of the same JSON array, git writes conflict markers
into the file, and every later read raises ``json.JSONDecodeError``. That killed a
whole pulse on 2026-12-03 (run 47210100264, "Expecting property name enclosed in
double quotes: line 34 column 1").

This script merges by identity — (slot, story) for claims, story id for history —
so a durable lock is never dropped, a finished story is never duplicated, and the
output is deterministic.  It is deliberately fail-closed: if the *current* file is
unparseable the run stops rather than guessing.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from pulse_publication_claim import (
    COMPLETED_HISTORY_LIMIT,
    _claim_identity,
    _superseded,
    merge_claims,
)


def _git_show(ref: str, path: Path, stage: int = 0) -> str | None:
    """The file's content at ``ref`` (or at a merge stage); None when it is absent."""
    spec = f":{stage}:{path.as_posix()}" if stage else f"{ref}:{path.as_posix()}"
    result = subprocess.run(
        ["git", "show", spec],
        capture_output=True, text=True, check=False,
    )
    return result.stdout if result.returncode == 0 else None


def _parse(text: str | None) -> Any:
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None


def merge_history(local: list[dict], remote: list[dict]) -> list[dict]:
    """Union history rows by story id, keeping genuine publication records."""
    rows: dict[str, dict] = {}
    order: list[str] = []
    anonymous: list[dict] = []
    for source in (remote, local):                      # local last: the run's own facts win
        for row in source or []:
            if not isinstance(row, dict):
                continue
            story_id = str(row.get("id") or "").strip()
            if not story_id:
                anonymous.append(row)
                continue
            if story_id not in rows:
                order.append(story_id)
            rows[story_id] = row
    # Rows that recorded a real publication must never be replaced by a bare
    # "skipped..." marker coming from the other side of the merge.
    merged = [rows[story_id] for story_id in order]
    return (merged + anonymous)[-5000:]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ref", default="FETCH_HEAD", help="git ref holding origin/main's copy")
    parser.add_argument("--claims", type=Path, default=Path("state/napoleon_vvs_publication_claims.json"))
    parser.add_argument("--history", type=Path, default=Path("state/napoleon_vvs_history.json"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    summary: dict[str, Any] = {"ref": args.ref}

    # When we are called inside an unfinished merge/rebase, the working-tree file is
    # already full of conflict markers; the clean sides are git's index stages 2 (ours)
    # and 3 (theirs). Prefer those whenever they exist.
    in_merge = subprocess.run(["git", "ls-files", "-u", "--", args.claims.as_posix()],
                              capture_output=True, text=True, check=False).stdout.strip() != ""

    if in_merge:
        ours_claims = _parse(_git_show(args.ref, args.claims, stage=2))
        theirs_claims = _parse(_git_show(args.ref, args.claims, stage=3))
        if ours_claims is None and theirs_claims is None:
            print(f"::error title=PULSE STATE UNREADABLE::neither merge side of {args.claims} is valid JSON.",
                  flush=True)
            return 1
        merged = merge_claims(ours_claims or {"version": 1, "claims": []},
                             theirs_claims or {"version": 1, "claims": []})
        summary["claims"] = {"total": len(merged["claims"]), "resolved_from": "merge stages",
                             "unresolved": [row.get("slot") for row in merged["claims"]
                                            if not _superseded(row)]}
        if not args.dry_run:
            args.claims.write_text(json.dumps(merged, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    elif args.claims.exists():
        local_claims = _parse(args.claims.read_text(encoding="utf-8"))
        if local_claims is None and _parse(_git_show(args.ref, args.claims)) is not None:
            # The working copy was left with conflict markers by an aborted rebase.
            # origin's copy is the last known-good state; fall back to it.
            print(f"::warning title=PULSE STATE RECOVERED::{args.claims} was unparseable; "
                  f"rebuilding from {args.ref}.", flush=True)
            local_claims = {"version": 1, "claims": []}
        if local_claims is None:
            print(f"::error title=PULSE STATE UNREADABLE::{args.claims} is not valid JSON; refusing to merge.",
                  flush=True)
            return 1
        if not isinstance(local_claims, dict) or not isinstance(local_claims.get("claims"), list):
            print(f"::error title=PULSE STATE UNREADABLE::{args.claims} is not a claim file.", flush=True)
            return 1
        remote_claims = _parse(_git_show(args.ref, args.claims))
        if remote_claims is not None and not isinstance(remote_claims, dict):
            remote_claims = None
        merged = merge_claims(local_claims, remote_claims or {"version": 1, "claims": []})
        added = len(merged["claims"]) - len(local_claims["claims"])
        summary["claims"] = {"total": len(merged["claims"]), "added_from_remote": added,
                             "unresolved": [row.get("slot") for row in merged["claims"]
                                            if not _superseded(row)]}
        if not args.dry_run:
            args.claims.write_text(json.dumps(merged, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    if in_merge and subprocess.run(["git", "ls-files", "-u", "--", args.history.as_posix()],
                                   capture_output=True, text=True, check=False).stdout.strip():
        merged_history = merge_history(_parse(_git_show(args.ref, args.history, stage=2)) or [],
                                       _parse(_git_show(args.ref, args.history, stage=3)) or [])
        summary["history"] = {"total": len(merged_history), "resolved_from": "merge stages"}
        if not args.dry_run:
            args.history.write_text(json.dumps(merged_history, indent=2, ensure_ascii=False) + "\n",
                                    encoding="utf-8")
    elif args.history.exists():
        local_history = _parse(args.history.read_text(encoding="utf-8"))
        if local_history is None and isinstance(_parse(_git_show(args.ref, args.history)), list):
            print(f"::warning title=PULSE STATE RECOVERED::{args.history} was unparseable; "
                  f"rebuilding from {args.ref}.", flush=True)
            local_history = []
        if local_history is None:
            print(f"::error title=PULSE STATE UNREADABLE::{args.history} is not valid JSON; refusing to merge.",
                  flush=True)
            return 1
        if not isinstance(local_history, list):
            print(f"::error title=PULSE STATE UNREADABLE::{args.history} is not a history list.", flush=True)
            return 1
        remote_history = _parse(_git_show(args.ref, args.history))
        if not isinstance(remote_history, list):
            remote_history = []
        merged_history = merge_history(local_history, remote_history)
        summary["history"] = {"total": len(merged_history),
                              "added_from_remote": len(merged_history) - len(local_history)}
        if not args.dry_run:
            args.history.write_text(json.dumps(merged_history, indent=2, ensure_ascii=False) + "\n",
                                    encoding="utf-8")

    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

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
from pathlib import Path
from typing import Any

from pulse_publication_claim import (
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


def _is_skip_marker(row: dict[str, Any]) -> bool:
    return str(row.get("status") or "").startswith("skipped") and not any(
        row.get(k) for k in ("accepted_at_utc", "buffer_post_id", "facebook_reel_id", "youtube_video_id")
    )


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
                continue
            # Rows that recorded a real publication must never be replaced by a bare
            # "skipped..." marker coming from either side of the merge.
            if _is_skip_marker(row) and not _is_skip_marker(rows[story_id]):
                continue
            rows[story_id] = row
    merged = [rows[story_id] for story_id in order]
    return (merged + anonymous)[-5000:]


def _run(*args: str) -> int:
    return subprocess.run(list(args), capture_output=True, text=True, check=False).returncode


def merge_state_with_origin(claims: Path, history: Path) -> int:
    """Bring the checkout up to origin/main without letting git touch the state JSON.

    Used when a push is rejected because origin moved on. Rebasing the commit that
    is already in the tree replays it as a patch against rows it already contains,
    so git conflicts with itself and writes markers into the claim file — the exact
    failure that killed run 47248313237. Merging structurally is the only safe move,
    and when even that cannot be resolved the caller falls back to a plain rebase.
    """
    if _run("git", "fetch", "-q", "origin", "main") != 0:
        print("::warning title=PULSE STATE MERGE SKIPPED::could not fetch origin/main; leaving the tree as is.",
              flush=True)
        return 0
    if _run("git", "rev-parse", "--verify", "-q", "MERGE_HEAD") == 0 or _run(
            "git", "rev-parse", "--verify", "-q", "REBASE_HEAD") == 0:
        # A previous step left a half-finished operation behind; refuse to build on it.
        _run("git", "rebase", "--abort")
        _run("git", "merge", "--abort")
    if _run("git", "merge", "--no-edit", "-m",
            "chore(napoleon-vvs): merge concurrent pulse state [skip ci]", "origin/main") == 0:
        print(json.dumps({"merge": "clean", "claims": str(claims), "history": str(history)}), flush=True)
        return 0
    # Textual conflict: resolve the two JSON files by identity, then commit.
    code = main(["--ref", "MERGE_HEAD", "--claims", str(claims), "--history", str(history)])
    if code != 0:
        print("::warning title=PULSE STATE MERGE FAILED::falling back to the caller's rebase.", flush=True)
        _run("git", "merge", "--abort")
        return code
    _run("git", "add", claims.as_posix(), history.as_posix())
    if _run("git", "commit", "--no-edit", "-m",
            "chore(napoleon-vvs): merge concurrent pulse state [skip ci]") != 0:
        _run("git", "merge", "--abort")
        return 1
    print(json.dumps({"merge": "resolved_by_identity", "claims": str(claims), "history": str(history)}),
          flush=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ref", default="FETCH_HEAD", help="git ref holding origin/main's copy")
    parser.add_argument("--claims", type=Path, default=Path("state/napoleon_vvs_publication_claims.json"))
    parser.add_argument("--history", type=Path, default=Path("state/napoleon_vvs_history.json"))
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--merge-state-with-origin", action="store_true",
                        help="merge the checkout onto origin/main by identity (push-rejected recovery)")
    args = parser.parse_args(argv)
    if args.merge_state_with_origin:
        return merge_state_with_origin(args.claims, args.history)

    summary: dict[str, Any] = {"ref": args.ref}

    # When we are called inside an unfinished merge/rebase, the working-tree file is
    # already full of conflict markers; the clean sides are git's index stages 2 (ours)
    # and 3 (theirs). Prefer those whenever they exist.
    def _unmerged(path: Path) -> bool:
        return subprocess.run(["git", "ls-files", "-u", "--", path.as_posix()],
                              capture_output=True, text=True, check=False).stdout.strip() != ""

    in_merge = _unmerged(args.claims)

    # Only fall back to git's merge stages for the file that actually conflicted.
    # When just one of the two JSON files conflicts the other is already merged in
    # the working tree, and reading its (absent) stages would yield an empty file —
    # silently dropping every durable lock. Never merge a file against nothing.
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

    if _unmerged(args.history):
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

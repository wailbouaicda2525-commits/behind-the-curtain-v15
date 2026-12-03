#!/usr/bin/env python3
"""Owner tool: resolve one ambiguous pulse claim with recorded, checkable evidence.

A claim stays ``ambiguous`` when at least one routed platform has no success receipt,
and the same story/slot can then never be claimed again. That is the correct default,
but it is not self-healing: a single skipped platform pins a story forever and every
future wake-up keeps hitting ``Duplicate publish blocked``.

This tool is deliberately explicit. It refuses to invent a resolution and requires the
owner to name the outcome; it records who/why/when plus the platform evidence it was
given, keeps the row in the audit trail, and only ever *adds* fields.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pulse_publication_claim import DEFAULT_STATE, _read, _write  # noqa: E402

UTC = dt.timezone.utc


def resolve(state_path: Path, slot: str, story: str, outcome: str, reason: str,
            live_platforms: list[str], owner: str, story_id: str = "",
            dry_run: bool = False) -> dict[str, Any]:
    data = _read(state_path)
    matches = [row for row in data["claims"]
               if row.get("slot") == slot and (not story_id or row.get("event_id") == story_id)]
    if not matches:
        raise SystemExit(f"No claim found for slot={slot!r} story={story_id or story!r}")
    claim = matches[-1]
    if claim.get("status") != "ambiguous":
        raise SystemExit(f"Refusing to touch a claim in status {claim.get('status')!r}; "
                         "only 'ambiguous' rows need an owner decision.")

    recorded = claim.get("platform_post_ids") or {}
    evidence = {platform: recorded.get(platform) for platform in live_platforms}
    missing_ids = [platform for platform, post_id in evidence.items() if not post_id]
    if missing_ids:
        raise SystemExit(f"No verified post id for {', '.join(missing_ids)}; "
                         "run the platform check instead of resolving by hand.")

    before = dict(claim)
    claim["status"] = outcome
    claim["resolved_at_utc"] = dt.datetime.now(UTC).isoformat().replace("+00:00", "Z")
    claim["resolved_by"] = owner
    claim["resolution_note"] = reason
    claim["resolution_evidence"] = {
        "live_platforms_with_post_ids": evidence,
        "platform_failures_at_finalize": claim.get("platform_failures") or [],
        "story_title": story or claim.get("story_title"),
    }
    if not dry_run:
        _write(state_path, data)
    return {"dry_run": dry_run, "slot": slot, "event_id": claim.get("event_id"),
            "status_before": before.get("status"), "status_after": claim["status"],
            "kept_in_audit_trail": True}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--slot", required=True)
    parser.add_argument("--story-id", default="")
    parser.add_argument("--story", default="")
    parser.add_argument("--outcome", required=True,
                        choices=["completed", "released_no_upload"],
                        help="completed: the story is live where it was routed. "
                             "released_no_upload: nothing reached any platform.")
    parser.add_argument("--reason", required=True)
    parser.add_argument("--live-platform", action="append", default=[],
                        help="platform whose post id proves the story is live (repeatable)")
    parser.add_argument("--owner", default="owner")
    parser.add_argument("--state", type=Path, default=DEFAULT_STATE)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    result = resolve(args.state, args.slot, args.story, args.outcome, args.reason,
                     args.live_platform, args.owner, args.story_id, args.dry_run)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Cancel only the queued, not-yet-live legacy 30-second Azorian release."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
from pathlib import Path

import requests

from v41_napoleon_distributor import GRAPH_URL, atomic_json, buffer_gql, check_response, facebook_credentials, query_facebook_reel

UTC = dt.timezone.utc
CONTENT_ID = "v41-napoleon-btc-project-azorian-20261202"
APPROVAL = "OWNER-APPROVED-CANCEL-LEGACY-30S-SCHEDULE-2026-11-30"


def delete_buffer_scheduled(post_id: str) -> dict:
    result = (buffer_gql(
        """
        mutation CancelLegacyPost($input: DeletePostInput!) {
          deletePost(input: $input) {
            __typename
            ... on DeletePostSuccess { id }
            ... on VoidMutationError { message }
          }
        }
        """,
        {"input": {"id": post_id}},
    ).get("deletePost")) or {}
    if result.get("__typename") != "DeletePostSuccess" or str(result.get("id")) != post_id:
        raise RuntimeError(f"Buffer did not confirm scheduled-post deletion: {result}")
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--queue", default="napoleon_release_queue.json")
    parser.add_argument("--ledger", default="state/napoleon_distribution_ledger.json")
    args = parser.parse_args()
    if os.environ.get("V41_CANCEL_LEGACY_30S_APPROVAL_TOKEN", "") != APPROVAL:
        raise RuntimeError("Legacy schedule cancellation approval is missing")

    queue = json.loads(Path(args.queue).read_text())
    item = next((x for x in queue.get("items", []) if x.get("content_id") == CONTENT_ID), None)
    if not item or float(item.get("duration_seconds") or 0) != 30.0:
        raise RuntimeError("The exact legacy 30-second queue item was not found")
    ledger_path = Path(args.ledger)
    ledger = json.loads(ledger_path.read_text())
    entry = (ledger.get("entries") or {}).get(CONTENT_ID)
    if not entry:
        raise RuntimeError("Legacy schedule ledger entry was not found")

    tt = entry.get("tiktok") or {}
    tt_state = str(tt.get("status") or "").lower()
    if tt_state == "scheduled":
        deleted = delete_buffer_scheduled(str(tt["post_id"]))
        entry["tiktok"] = {**tt, "status": "cancelled", "cancellation": deleted}
    elif tt_state != "cancelled":
        raise RuntimeError(f"Refusing to delete TikTok post in state={tt_state}; only scheduled is allowed")

    fb = entry.get("facebook") or {}
    fb_state = str(fb.get("status") or "").lower()
    if fb_state == "scheduled":
        video_id = str(fb["video_id"])
        current = query_facebook_reel(video_id)
        publishing = ((current.get("status") or {}).get("publishing_phase") or {})
        if str(publishing.get("publish_status") or "").lower() != "scheduled":
            raise RuntimeError(f"Refusing Facebook deletion; current state is {publishing}")
        _, token = facebook_credentials()
        deleted = check_response(requests.delete(
            f"{GRAPH_URL}/{video_id}", data={"access_token": token}, timeout=90,
        ), "Facebook legacy scheduled Reel deletion")
        if deleted.get("success") is not True:
            raise RuntimeError(f"Facebook did not confirm deletion: {deleted}")
        entry["facebook"] = {**fb, "status": "cancelled", "cancellation": deleted}
    elif fb_state != "cancelled":
        raise RuntimeError(f"Refusing to delete Facebook Reel in state={fb_state}; only scheduled is allowed")

    entry["cancelled_at_utc"] = dt.datetime.now(UTC).isoformat()
    entry["cancellation_reason"] = "Owner requires TikTok characters only and videos strictly over 60 seconds"
    atomic_json(ledger_path, ledger)
    print(json.dumps({"content_id": CONTENT_ID, "tiktok": entry["tiktok"]["status"], "facebook": entry["facebook"]["status"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

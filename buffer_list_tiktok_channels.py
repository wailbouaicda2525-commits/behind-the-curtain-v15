#!/usr/bin/env python3
"""List the TikTok channels connected to Buffer (read-only) and how the publisher classifies them.

Use it once to copy the SECOND channel's id into the GitHub secret
``BUFFER_BTC_TIKTOK_CHANNEL_2_ID``.  Needs ``BUFFER_API_KEY`` (and optionally
``BUFFER_BTC_TIKTOK_CHANNEL_ID``) in the environment.  Never writes anything.
"""
from __future__ import annotations

import os
import sys

from tiktok_buffer_v21 import EXCLUDED_TIKTOK_IDS, EXCLUDED_NAME_TOKENS, _buffer_gql, find_btc_tiktok_channel


def list_tiktok_channels() -> list[dict]:
    rows: list[dict] = []
    org_data = _buffer_gql("query { account { organizations { id name } } }")
    for org in ((org_data.get("account") or {}).get("organizations")) or []:
        channels = _buffer_gql(
            """
            query TikTokChannels($orgId: OrganizationId!) {
              channels(input: { organizationId: $orgId }) { id name displayName service isDisconnected }
            }
            """,
            {"orgId": org["id"]},
        ).get("channels") or []
        for channel in channels:
            if str(channel.get("service", "")).lower() != "tiktok":
                continue
            cname = f"{channel.get('name', '')} {channel.get('displayName', '')}".lower()
            role = "primary"
            if str(channel.get("id")) in EXCLUDED_TIKTOK_IDS or any(tok in cname for tok in EXCLUDED_NAME_TOKENS):
                role = "excluded (other brand — never used)"
            elif channel.get("isDisconnected"):
                role = "disconnected"
            rows.append({
                "organization": org.get("name"),
                "id": str(channel.get("id")),
                "name": channel.get("displayName") or channel.get("name"),
                "role": role,
            })
    return rows


def main() -> int:
    if not os.environ.get("BUFFER_API_KEY", "").strip():
        print("BUFFER_API_KEY is not set.", file=sys.stderr)
        return 2
    rows = list_tiktok_channels()
    try:
        primary_id, primary_name = find_btc_tiktok_channel()
    except Exception:
        primary_id, primary_name = None, None
    for row in rows:
        if primary_id and row["id"] == str(primary_id):
            row["role"] = "primary (channel 1)"
        elif row["role"] == "primary":
            row["role"] = "candidate for channel 2 -> put its id in BUFFER_BTC_TIKTOK_CHANNEL_2_ID"
    print(f"Resolved primary channel: {primary_id} ({primary_name})")
    for row in rows:
        print(f"- {row['id']}  |  {row['name']}  |  {row['role']}  |  org={row['organization']}")
    if not rows:
        print("No TikTok channel is connected in Buffer.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

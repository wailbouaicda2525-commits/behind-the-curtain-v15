#!/usr/bin/env python3
"""Inventory and retrofit Behind The Curtain Shorts, never touching video content."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from retrofit_thumbnails_v21 import CURATED_VIDEO_SPECS, _parse_iso_duration_sec
from v41_youtube_longform_uploader import verify_btc_channel, youtube_service

# Verified from the owner's last published Short; never rely on the title alone.
CHANNEL_ID = "UCL-K8JsZ68sjxMLB_bPmqGw"


def inventory(yt):
    channel = verify_btc_channel(yt)
    if channel["id"] != CHANNEL_ID:
        raise RuntimeError("OAuth is not the verified Behind The Curtain channel")
    ch = yt.channels().list(part="contentDetails", id=CHANNEL_ID).execute()["items"][0]
    playlist = ch["contentDetails"]["relatedPlaylists"]["uploads"]
    ids, token = [], None
    while True:
        result = yt.playlistItems().list(part="contentDetails", playlistId=playlist, maxResults=50, pageToken=token).execute()
        ids.extend(item["contentDetails"]["videoId"] for item in result.get("items", []))
        token = result.get("nextPageToken")
        if not token:
            break
    videos = []
    for start in range(0, len(ids), 50):
        batch = yt.videos().list(part="snippet,contentDetails,status", id=",".join(ids[start:start + 50]), maxResults=50).execute()
        for item in batch.get("items", []):
            if item["snippet"].get("channelId") != CHANNEL_ID:
                raise RuntimeError("A video belongs to another channel")
            title = item["snippet"]["title"]
            seconds = _parse_iso_duration_sec(item["contentDetails"].get("duration"))
            known = CURATED_VIDEO_SPECS.get(item["id"], {})
            thumbs = item["snippet"].get("thumbnails") or {}
            reasons = []
            if "shortsAspectRatio" in thumbs:
                reasons.append("shorts_thumbnail")
            if "#short" in title.lower():
                reasons.append("title_has_shorts")
            if known.get("is_short") is True:
                reasons.append("curated_short")
            videos.append({"id": item["id"], "title": title, "duration_seconds": seconds,
                           "visibility": item.get("status", {}).get("privacyStatus"),
                           "short_indicators": reasons, "thumbnail_keys": sorted(thumbs)})
    return {"channel": channel, "videos": videos}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", required=True)
    args = parser.parse_args()
    result = inventory(youtube_service())
    path = Path(args.report)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"::notice title=SHORTS INVENTORY::{len(result['videos'])} channel videos; "
          f"{sum(bool(v['short_indicators']) for v in result['videos'])} identified as Shorts", flush=True)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Inventory and retrofit Behind The Curtain Shorts, never touching video content."""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from retrofit_thumbnails_v21 import CURATED_VIDEO_SPECS, _parse_iso_duration_sec, fetch_archival_photos_for_video
from v41_youtube_longform_uploader import verify_btc_channel, youtube_service
from cover_ideas import compose_idea, render_idea_cover
from platform_specs import check_youtube_thumbnail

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


# Exact video IDs from the verified BTC channel inventory, with event-focused names and source queries.
EVENTS = {
    "n5wUHhtxdVI": ("STARFISH PRIME", "Starfish Prime"),
    "PS9Zd0n1Lqo": ("SECRET CITY", "Closed city"),
    "A8AY73deNuo": ("CHEYENNE MOUNTAIN", "Cheyenne Mountain Complex"),
    "wR3ly59f5aE": ("OPERATION MINCEMEAT", "Operation Mincemeat"),
    "W8Uecs5wYRo": ("U-2 INCIDENT", "1960 U-2 incident"),
    "6zraBvsR92g": ("CAMP CENTURY", "Camp Century"),
    "47W1xfzILTo": ("GOLDSBORO BOMBS", "1961 Goldsboro B-52 crash"),
    "slZHuN2oS1M": ("OPERATION PAPERCLIP", "Operation Paperclip"),
    "UFASu1GdEXU": ("ALCATRAZ ESCAPE", "June 1962 Alcatraz escape"),
    "GVDungL64vA": ("D. B. COOPER", "D. B. Cooper"),
    "kXm0hXh7UlQ": ("NUCLEAR FALSE ALARM", "1983 Soviet nuclear false alarm incident"),
    "ThjCOZuwY9Q": ("BERLIN SPY TUNNEL", "Operation Gold"),
    "DosLi1gUL24": ("PROJECT AZORIAN", "Project Azorian"),
}


def retrofit(yt, videos, work_dir, report_path, only_ids=None):
    """Modify only inventoried public BTC Shorts. Back up the previous image before each write."""
    import requests
    from googleapiclient.http import MediaFileUpload

    root = Path(work_dir)
    root.mkdir(parents=True, exist_ok=True)
    selected = set(only_ids or EVENTS)
    if selected - EVENTS.keys():
        raise ValueError("Unknown video ID; refusing to modify an unreviewed video")
    results = []
    for v in videos:
        vid = v["id"]
        if vid not in selected:
            continue
        row = {"id": vid, "title": v["title"], "status": "pending"}
        results.append(row)
        try:
            if v["visibility"] != "public" or not v["short_indicators"] or not 0 < v["duration_seconds"] <= 180:
                raise ValueError("Not a verified public Short")
            info = yt.videos().list(part="snippet", id=vid).execute()["items"][0]
            if info["snippet"]["channelId"] != CHANNEL_ID:
                raise ValueError("Unexpected channel")
            thumbs = info["snippet"].get("thumbnails") or {}
            old = thumbs.get("shortsAspectRatio") or thumbs.get("high") or {}
            response = requests.get(old.get("url", ""), timeout=30)
            response.raise_for_status()
            (root / f"before_{vid}.jpg").write_bytes(response.content)
            name, wiki = EVENTS[vid]
            photos = fetch_archival_photos_for_video(vid, v["title"], {"wiki": [wiki]}, str(root / "photos"))
            if not photos:
                raise ValueError("No matching archival image; original thumbnail retained")
            idea, layout = compose_idea("youtube:" + vid, name)
            out = root / f"after_{vid}.jpg"
            render_idea_cover(photos[0], name, out, idea, layout)
            check_youtube_thumbnail(out)
            yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(out), mimetype="image/jpeg")).execute()
            row.update(status="accepted", name=name, thumbnail_size="1080x1920", short_url=f"https://www.youtube.com/shorts/{vid}")
            # A returned shortsAspectRatio alone is not proof that the new image propagated.
            time.sleep(3)
            new_info = yt.videos().list(part="snippet", id=vid).execute()["items"][0]
            row["shorts_aspect_available"] = "shortsAspectRatio" in (new_info["snippet"].get("thumbnails") or {})
        except Exception as exc:
            row.update(status="failed", error=str(exc)[:400])
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps({"channel_id": CHANNEL_ID, "results": results}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return results



def verify_live(yt, directory, report_path):
    """Compare YouTube's public 9:16 thumbnail to the uploaded image; no changes."""
    import io
    import requests
    import numpy as np
    from PIL import Image

    verify_btc_channel(yt)
    results = []
    for path in sorted(Path(directory).rglob("after_*.jpg")):
        vid = path.stem.removeprefix("after_")
        if vid not in EVENTS:
            continue
        row = {"id": vid, "status": "unverified"}
        try:
            info = yt.videos().list(part="snippet", id=vid).execute()["items"][0]
            if info["snippet"].get("channelId") != CHANNEL_ID:
                raise ValueError("Unexpected channel")
            url = info["snippet"]["thumbnails"]["shortsAspectRatio"]["url"]
            response = requests.get(url + ("&" if "?" in url else "?") + "btc_verify=" + str(time.time_ns()), timeout=30)
            response.raise_for_status()
            with Image.open(io.BytesIO(response.content)) as shown, Image.open(path) as intended:
                row["live_size"] = list(shown.size)
                a = np.asarray(shown.convert("RGB").resize((90, 160)), dtype=np.float32)
                b = np.asarray(intended.convert("RGB").resize((90, 160)), dtype=np.float32)
                error = float(np.mean(np.abs(a - b)))
                row["mean_pixel_error"] = round(error, 2)
                row["status"] = "matched" if error < 20.0 and abs(shown.width / shown.height - 9 / 16) < 0.03 else "unverified"
        except Exception as exc:
            row["error"] = str(exc)[:300]
        results.append(row)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps({"channel_id": CHANNEL_ID, "results": results}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return results

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", required=True)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--only-ids", default="")
    parser.add_argument("--work-dir", default="/tmp/btc_shorts_covers")
    args = parser.parse_args()
    yt = youtube_service()
    result = inventory(yt)
    path = Path(args.report)
    path.parent.mkdir(parents=True, exist_ok=True)
    if args.verify:
        rows = verify_live(yt, args.work_dir, path)
        print(f"::notice title=VISIBLE SHORTS COVERS::{sum(x['status'] == 'matched' for x in rows)} matched / {len(rows)} checked", flush=True)
    elif args.apply:
        selected = [x.strip() for x in args.only_ids.split(",") if x.strip()]
        rows = retrofit(yt, result["videos"], args.work_dir, path, selected or None)
        print(f"::notice title=SHORTS COVERS::{sum(x['status'] == 'accepted' for x in rows)} accepted; "
              f"{sum(x['status'] == 'failed' for x in rows)} failed; propagation not verified", flush=True)
    else:
        path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"::notice title=SHORTS INVENTORY::{len(result['videos'])} channel videos; "
              f"{sum(bool(v['short_indicators']) for v in result['videos'])} identified as Shorts", flush=True)


if __name__ == "__main__":
    main()

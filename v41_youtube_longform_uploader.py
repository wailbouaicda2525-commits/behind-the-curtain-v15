#!/usr/bin/env python3
"""V41 uploader for Behind The Curtain NAPOLEON 16:9 documentaries.

Uploads a completed documentary as private and assigns a native YouTube
``publishAt`` at exactly 20:00 America/New_York. The OAuth channel is verified
before every write so another channel can never be selected accidentally.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import time
from pathlib import Path
from zoneinfo import ZoneInfo

from v41_longform_guard import assert_v41_longform_publish

UTC = dt.timezone.utc
EASTERN = ZoneInfo("America/New_York")
EXPECTED_TITLE = "behind the curtain"


def youtube_service():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    refresh_token = os.environ.get("YOUTUBE_REFRESH_TOKEN", "").strip()
    client_id = os.environ.get("YOUTUBE_CLIENT_ID", "").strip()
    client_secret = os.environ.get("YOUTUBE_CLIENT_SECRET", "").strip()
    if not (refresh_token and client_id and client_secret):
        raise RuntimeError("Missing Behind The Curtain YouTube OAuth secrets")
    creds = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=client_id,
        client_secret=client_secret,
        scopes=[
            "https://www.googleapis.com/auth/youtube.upload",
            "https://www.googleapis.com/auth/youtube.force-ssl",
        ],
    )
    creds.refresh(Request())
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def verify_btc_channel(yt=None) -> dict:
    yt = yt or youtube_service()
    response = yt.channels().list(part="id,snippet", mine=True).execute()
    channels = response.get("items") or []
    if len(channels) != 1:
        raise RuntimeError(f"Expected exactly one OAuth YouTube channel, found {len(channels)}")
    channel = channels[0]
    title = str((channel.get("snippet") or {}).get("title") or "").strip()
    expected = os.environ.get("V41_EXPECTED_YOUTUBE_CHANNEL_TITLE", EXPECTED_TITLE).strip().lower()
    if expected not in title.lower():
        raise RuntimeError(f"YouTube OAuth is connected to '{title}', not Behind The Curtain")
    return {"id": str(channel["id"]), "title": title}


def next_20_eastern(now_utc: dt.datetime | None = None, minimum_lead_minutes: int = 20) -> dt.datetime:
    now = (now_utc or dt.datetime.now(UTC)).astimezone(UTC)
    local = now.astimezone(EASTERN)
    target_local = dt.datetime.combine(local.date(), dt.time(20, 0), tzinfo=EASTERN)
    if target_local.astimezone(UTC) <= now + dt.timedelta(minutes=minimum_lead_minutes):
        target_local += dt.timedelta(days=1)
    return target_local.astimezone(UTC)


def assert_youtube_slot_free(yt, due_iso: str) -> None:
    """Prevent a second Behind The Curtain video from occupying the same daily slot."""
    search = yt.search().list(
        part="id", forMine=True, type="video", order="date", maxResults=50
    ).execute()
    ids = [str(x.get("id", {}).get("videoId") or "") for x in (search.get("items") or [])]
    ids = [x for x in ids if x]
    if not ids:
        return
    videos = yt.videos().list(part="id,status,snippet", id=",".join(ids)).execute()
    for item in videos.get("items") or []:
        scheduled = str((item.get("status") or {}).get("publishAt") or "").replace(".000Z", "Z")
        if scheduled == due_iso:
            raise RuntimeError(
                f"[V41 DAILY GUARD] YouTube slot {due_iso} is already occupied by video {item.get('id')}"
            )


def set_thumbnail_after_processing(yt, video_id: str, thumbnail_path: str | Path) -> bool:
    from googleapiclient.http import MediaFileUpload

    thumbnail = Path(thumbnail_path)
    if not thumbnail.exists():
        return False
    for poll in range(30):
        data = yt.videos().list(part="processingDetails", id=video_id).execute()
        items = data.get("items") or []
        status = ((items[0].get("processingDetails") or {}).get("processingStatus") if items else "")
        if status == "succeeded":
            break
        if status in {"failed", "terminated"}:
            raise RuntimeError(f"YouTube processing failed for {video_id}: {status}")
        time.sleep(10)
    yt.thumbnails().set(
        videoId=video_id,
        media_body=MediaFileUpload(str(thumbnail), mimetype="image/jpeg"),
    ).execute()
    return True


def upload_documentary(
    mp4_path: str | Path,
    title: str,
    description: str,
    tags: list[str],
    thumbnail_path: str | Path | None = None,
    publish_at: dt.datetime | None = None,
) -> dict:
    assert_v41_longform_publish()
    from googleapiclient.http import MediaFileUpload

    video = Path(mp4_path)
    if not video.exists() or video.stat().st_size <= 0:
        raise RuntimeError(f"Long-form master is missing: {video}")
    yt = youtube_service()
    channel = verify_btc_channel(yt)
    due = (publish_at or next_20_eastern()).astimezone(UTC)
    if due <= dt.datetime.now(UTC) + dt.timedelta(minutes=10):
        raise RuntimeError("YouTube publishAt must remain more than 10 minutes in the future")
    due_iso = due.strftime("%Y-%m-%dT%H:%M:%SZ")
    assert_youtube_slot_free(yt, due_iso)
    body = {
        "snippet": {
            "title": title[:98],
            "description": description[:4900],
            "tags": tags[:20],
            "categoryId": "27",
            "defaultLanguage": "en",
            "defaultAudioLanguage": "en",
        },
        "status": {
            "privacyStatus": "private",
            "publishAt": due_iso,
            "selfDeclaredMadeForKids": False,
        },
    }
    request = yt.videos().insert(
        part="snippet,status",
        body=body,
        media_body=MediaFileUpload(str(video), mimetype="video/mp4", chunksize=8 * 1024 * 1024, resumable=True),
    )
    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            print(f"[V41 YOUTUBE UPLOAD] {int(status.progress() * 100)}%", flush=True)
    video_id = str(response["id"])
    thumbnail_set = False
    if thumbnail_path:
        thumbnail_set = set_thumbnail_after_processing(yt, video_id, thumbnail_path)
    if not thumbnail_set:
        raise RuntimeError(f"[MINIATURE REQUIRED] YouTube did not accept the unique BTC long-form cover for {video_id}")
    readback = yt.videos().list(part="id,snippet,status,processingDetails", id=video_id).execute()
    item = (readback.get("items") or [{}])[0]
    actual_publish = str((item.get("status") or {}).get("publishAt") or "")
    privacy = str((item.get("status") or {}).get("privacyStatus") or "")
    if actual_publish and actual_publish.replace(".000Z", "Z") != due_iso:
        raise RuntimeError(f"YouTube returned an unexpected publishAt: {actual_publish}")
    result = {
        "video_id": video_id,
        "channel_id": channel["id"],
        "channel_title": channel["title"],
        "privacy_status": privacy,
        "publish_at_utc": actual_publish or due_iso,
        "publish_at_eastern": due.astimezone(EASTERN).isoformat(),
        "url": f"https://www.youtube.com/watch?v={video_id}",
        "processing_status": str((item.get("processingDetails") or {}).get("processingStatus") or "processing"),
    }
    print(f"[V41 YOUTUBE SCHEDULED] {json.dumps(result, ensure_ascii=False, sort_keys=True)}", flush=True)
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify-route", action="store_true")
    parser.add_argument("--print-next-slot", action="store_true")
    args = parser.parse_args()
    if args.verify_route:
        print(json.dumps(verify_btc_channel(), ensure_ascii=False, sort_keys=True))
    if args.print_next_slot:
        due = next_20_eastern()
        print(json.dumps({"utc": due.isoformat(), "eastern": due.astimezone(EASTERN).isoformat()}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

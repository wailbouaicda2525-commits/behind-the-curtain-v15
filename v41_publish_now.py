#!/usr/bin/env python3
"""One-time, owner-authorized immediate V41 Behind The Curtain launch.

Moves the already-approved D.B. Cooper NAPOLEON Short from its scheduled slot
to immediate delivery on the same TikTok/Facebook routes, and makes the already
uploaded East Berlin documentary public on the verified Behind The Curtain
YouTube channel. Daily automation remains unchanged for subsequent releases.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import time
from pathlib import Path
from typing import Any

import requests

from v41_napoleon_distributor import (
    GRAPH_URL,
    atomic_json,
    buffer_gql,
    check_response,
    download_and_verify,
    facebook_credentials,
    find_btc_tiktok_channel,
    iso_z,
    load_json,
    query_buffer_post,
    query_facebook_reel,
    utc_now,
)
from v41_publication_guard import assert_v41_napoleon_distribution
from v41_youtube_longform_uploader import verify_btc_channel, youtube_service

CONFIRM = "PUBLISH_BEHIND_THE_CURTAIN_NOW"
APPROVAL = "OWNER-APPROVED-V41-BTC-START-NOW-2026-11-30"


def assert_immediate_authorization(confirm: str) -> None:
    if os.environ.get("V41_IMMEDIATE_RELEASE_ENABLED", "") != "1":
        raise RuntimeError("V41 immediate release is not enabled")
    if os.environ.get("V41_IMMEDIATE_RELEASE_APPROVAL_TOKEN", "") != APPROVAL:
        raise RuntimeError("V41 immediate release approval token is missing")
    if confirm != CONFIRM:
        raise RuntimeError(f"Immediate publication requires exact confirmation: {CONFIRM}")


def publish_buffer_post_now(post_id: str) -> dict[str, Any]:
    assert_v41_napoleon_distribution("tiktok")
    result = (buffer_gql(
        """
        mutation V41PublishPostNow($input: PublishPostNowInput!) {
          publishPostNow(input: $input) {
            __typename
            ... on PostActionSuccess {
              post { id status dueAt sentAt externalLink }
            }
            ... on MutationError { message }
          }
        }
        """,
        {"input": {"id": post_id}},
    ).get("publishPostNow")) or {}
    if result.get("__typename") != "PostActionSuccess" or not result.get("post"):
        raise RuntimeError(f"Buffer rejected immediate TikTok publication: {result}")
    return result["post"]


def wait_buffer_post(org_id: str, channel_id: str, post_id: str, timeout_seconds: int = 420) -> dict[str, Any]:
    deadline = time.time() + timeout_seconds
    last: dict[str, Any] | None = None
    while time.time() < deadline:
        found = query_buffer_post(org_id, channel_id, post_id)
        if found:
            last = found
            state = str(found.get("status") or "").lower()
            print(f"[V41 NOW TIKTOK POLL] status={state}", flush=True)
            if state == "sent":
                return found
            if state == "error":
                raise RuntimeError(f"TikTok immediate publication failed in Buffer: {found}")
        time.sleep(12)
    if last and str(last.get("status") or "").lower() == "sending":
        return last
    raise RuntimeError(f"Timed out waiting for Buffer post {post_id}: {last}")


def delete_scheduled_facebook_reel(video_id: str) -> None:
    _, token = facebook_credentials()
    before = query_facebook_reel(video_id)
    publishing = ((before.get("status") or {}).get("publishing_phase") or {})
    state = str(publishing.get("publish_status") or "").lower()
    if state == "published":
        raise RuntimeError(f"Facebook Reel {video_id} is already published; refusing replacement")
    if state != "scheduled":
        raise RuntimeError(f"Expected a scheduled Facebook Reel, found state={state or 'unknown'}")
    response = requests.delete(
        f"{GRAPH_URL}/{video_id}",
        data={"access_token": token},
        timeout=90,
    )
    data = check_response(response, "Facebook scheduled Reel deletion")
    if data.get("success") is not True:
        raise RuntimeError(f"Facebook did not confirm scheduled Reel deletion: {data}")
    print(f"[V41 NOW FACEBOOK OLD SCHEDULE REMOVED] video_id={video_id}", flush=True)


def publish_facebook_reel_now(video_path: Path, title: str, description: str) -> dict[str, Any]:
    assert_v41_napoleon_distribution("facebook_reel")
    page_id, token = facebook_credentials()
    start = check_response(requests.post(
        f"{GRAPH_URL}/{page_id}/video_reels",
        data={"upload_phase": "start", "access_token": token},
        timeout=75,
    ), "Facebook immediate Reel start")
    video_id = str(start["video_id"])
    upload_url = start.get("upload_url") or f"https://rupload.facebook.com/video-upload/{os.environ.get('FB_GRAPH_VERSION', 'v24.0')}/{video_id}"
    size = video_path.stat().st_size
    with video_path.open("rb") as handle:
        check_response(requests.post(
            upload_url,
            headers={
                "Authorization": f"OAuth {token}",
                "offset": "0",
                "file_size": str(size),
                "Content-Type": "application/octet-stream",
            },
            data=handle,
            timeout=360,
        ), "Facebook immediate Reel upload")
    finish = check_response(requests.post(
        f"{GRAPH_URL}/{page_id}/video_reels",
        data={
            "upload_phase": "finish",
            "video_id": video_id,
            "video_state": "PUBLISHED",
            "title": title[:255],
            "description": description[:2050],
            "access_token": token,
        },
        timeout=150,
    ), "Facebook immediate Reel finish")
    if finish.get("success") is False:
        raise RuntimeError(f"Facebook rejected immediate Reel publication: {finish}")
    return {"video_id": video_id, "page_id": page_id, "finish_response": finish}


def wait_facebook_reel(video_id: str, timeout_seconds: int = 420) -> dict[str, Any]:
    deadline = time.time() + timeout_seconds
    last: dict[str, Any] | None = None
    while time.time() < deadline:
        last = query_facebook_reel(video_id)
        status = last.get("status") or {}
        publishing = status.get("publishing_phase") or {}
        state = str(publishing.get("publish_status") or "").lower()
        video_state = str(status.get("video_status") or "").lower()
        print(f"[V41 NOW FACEBOOK POLL] publish={state} video={video_state}", flush=True)
        if state == "published" and video_state == "ready":
            return last
        if state == "error" or video_state in {"error", "expired", "upload_failed"}:
            raise RuntimeError(f"Facebook immediate Reel failed: {last}")
        time.sleep(12)
    raise RuntimeError(f"Timed out waiting for Facebook Reel {video_id}: {last}")


def publish_short_now(queue_path: Path, ledger_path: Path, content_id: str, work_dir: Path) -> dict[str, Any]:
    queue = load_json(queue_path)
    ledger = load_json(ledger_path)
    item = next((x for x in queue.get("items", []) if str(x.get("content_id")) == content_id), None)
    if not item:
        raise RuntimeError(f"Approved Short content_id not found: {content_id}")
    qa = item.get("qa") or {}
    if not (qa.get("private_review_passed") or qa.get("auto_qa_passed")) or qa.get("rejected_v2_used"):
        raise RuntimeError("Immediate Short is not approved V41 NAPOLEON V1-derived media")
    entry = (ledger.get("entries") or {}).get(content_id)
    if not entry:
        raise RuntimeError(f"Distribution ledger entry not found: {content_id}")
    immediate = entry.setdefault("immediate_release", {})
    immediate.setdefault("requested_at_utc", iso_z(utc_now()))
    immediate.setdefault("original_release_at_utc", entry.get("release_at_utc"))

    video_path, media_qa = download_and_verify(item, work_dir)
    print(f"[V41 NOW SHORT QA] {json.dumps(media_qa, sort_keys=True)}", flush=True)
    org_id, channel_id, channel_name = find_btc_tiktok_channel()
    page_id, token = facebook_credentials()
    page = check_response(requests.get(
        f"{GRAPH_URL}/{page_id}", params={"fields": "id,name", "access_token": token}, timeout=60,
    ), "Facebook Page credential check")
    print(f"[V41 NOW ROUTES] TikTok={channel_name}; Facebook={page.get('name')}", flush=True)

    tiktok = entry.get("tiktok") or {}
    post_id = str(tiktok.get("post_id") or "")
    if not post_id:
        raise RuntimeError("Scheduled TikTok post id is missing")
    tiktok_state = str(tiktok.get("status") or "").lower()
    if tiktok_state == "scheduled":
        accepted = publish_buffer_post_now(post_id)
        tiktok["immediate_acceptance"] = accepted
        tiktok["status"] = str(accepted.get("status") or "sending").lower()
        tiktok["publish_now_requested_at_utc"] = iso_z(utc_now())
        atomic_json(ledger_path, ledger)
    verified_tiktok = wait_buffer_post(org_id, channel_id, post_id)
    tiktok["verification"] = verified_tiktok
    tiktok["status"] = str(verified_tiktok.get("status") or tiktok.get("status") or "").lower()
    tiktok["verified_at_utc"] = iso_z(utc_now())
    if verified_tiktok.get("externalLink"):
        tiktok["external_link"] = verified_tiktok["externalLink"]
    entry["tiktok"] = tiktok
    atomic_json(ledger_path, ledger)

    facebook = entry.get("facebook") or {}
    fb_state = str(facebook.get("status") or "").lower()
    if fb_state != "published":
        old_video_id = str(facebook.get("video_id") or "")
        if not immediate.get("facebook_old_schedule_deleted"):
            if not old_video_id:
                raise RuntimeError("Scheduled Facebook Reel id is missing")
            delete_scheduled_facebook_reel(old_video_id)
            immediate["facebook_old_video_id"] = old_video_id
            immediate["facebook_old_schedule_deleted"] = True
            immediate["facebook_old_schedule_deleted_at_utc"] = iso_z(utc_now())
            atomic_json(ledger_path, ledger)
        created = publish_facebook_reel_now(video_path, str(item["title"]), str(item["caption"]))
        facebook = {
            **created,
            "status": "publishing",
            "published_now_requested_at_utc": iso_z(utc_now()),
        }
        entry["facebook"] = facebook
        atomic_json(ledger_path, ledger)
    verified_facebook = wait_facebook_reel(str(entry["facebook"]["video_id"]))
    publishing = ((verified_facebook.get("status") or {}).get("publishing_phase") or {})
    entry["facebook"]["verification"] = verified_facebook
    entry["facebook"]["status"] = str(publishing.get("publish_status") or "published").lower()
    entry["facebook"]["verified_at_utc"] = iso_z(utc_now())
    permalink = verified_facebook.get("permalink_url")
    if permalink:
        entry["facebook"]["permalink_url"] = str(permalink) if str(permalink).startswith("http") else f"https://www.facebook.com{permalink}"

    immediate["completed_at_utc"] = iso_z(utc_now())
    immediate["status"] = "published_now"
    entry["last_verified_at_utc"] = iso_z(utc_now())
    atomic_json(ledger_path, ledger)
    result = {
        "content_id": content_id,
        "tiktok": entry["tiktok"],
        "facebook": entry["facebook"],
        "completed_at_utc": immediate["completed_at_utc"],
    }
    print(f"[V41 NOW SHORT COMPLETE] {json.dumps(result, ensure_ascii=False, sort_keys=True)}", flush=True)
    return result


def publish_youtube_now(video_id: str, history_path: Path) -> dict[str, Any]:
    yt = youtube_service()
    channel = verify_btc_channel(yt)
    response = yt.videos().list(part="id,snippet,status,processingDetails", id=video_id).execute()
    items = response.get("items") or []
    if len(items) != 1:
        raise RuntimeError(f"YouTube video was not found through Behind The Curtain OAuth: {video_id}")
    before = items[0]
    if str((before.get("snippet") or {}).get("channelId") or "") != channel["id"]:
        raise RuntimeError("YouTube target does not belong to Behind The Curtain")
    privacy = str((before.get("status") or {}).get("privacyStatus") or "")
    processing = str((before.get("processingDetails") or {}).get("processingStatus") or "")
    if processing not in {"succeeded", "processing"}:
        raise RuntimeError(f"YouTube video is not publishable: processing={processing}")
    if privacy != "public":
        status_before = before.get("status") or {}
        status_body: dict[str, Any] = {
            "privacyStatus": "public",
            "selfDeclaredMadeForKids": bool(status_before.get("selfDeclaredMadeForKids", False)),
        }
        for key in ("embeddable", "license", "publicStatsViewable"):
            if key in status_before:
                status_body[key] = status_before[key]
        yt.videos().update(part="status", body={"id": video_id, "status": status_body}).execute()
    deadline = time.time() + 180
    after: dict[str, Any] = {}
    while time.time() < deadline:
        data = yt.videos().list(part="id,snippet,status,processingDetails", id=video_id).execute()
        after = (data.get("items") or [{}])[0]
        state = str((after.get("status") or {}).get("privacyStatus") or "")
        print(f"[V41 NOW YOUTUBE POLL] privacy={state}", flush=True)
        if state == "public":
            break
        time.sleep(8)
    if str((after.get("status") or {}).get("privacyStatus") or "") != "public":
        raise RuntimeError(f"YouTube did not become public: {after.get('status')}")
    now_iso = iso_z(utc_now())
    history = load_json(history_path, [])
    for row in reversed(history):
        if str(row.get("video_id") or "") == video_id:
            row.setdefault("original_publish_at_utc", row.get("publish_at_utc"))
            row["published_now_at_utc"] = now_iso
            row["actual_privacy_status"] = "public"
            break
    else:
        raise RuntimeError(f"YouTube video {video_id} is not in the V41 long-form history")
    atomic_json(history_path, history)
    result = {
        "video_id": video_id,
        "channel_id": channel["id"],
        "channel_title": channel["title"],
        "privacy_status": "public",
        "published_now_at_utc": now_iso,
        "url": f"https://www.youtube.com/watch?v={video_id}",
    }
    print(f"[V41 NOW YOUTUBE COMPLETE] {json.dumps(result, ensure_ascii=False, sort_keys=True)}", flush=True)
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--confirm", required=True)
    parser.add_argument("--short-content-id", default="napoleon-db-cooper-v1")
    parser.add_argument("--youtube-video-id", default="B2t_ysoBJpo")
    parser.add_argument("--queue", default="napoleon_release_queue.json")
    parser.add_argument("--ledger", default="state/napoleon_distribution_ledger.json")
    parser.add_argument("--longform-history", default="state/longform_log.json")
    parser.add_argument("--work-dir", default="/tmp/v41_publish_now")
    args = parser.parse_args()
    assert_immediate_authorization(args.confirm)
    short = publish_short_now(Path(args.queue), Path(args.ledger), args.short_content_id, Path(args.work_dir))
    documentary = publish_youtube_now(args.youtube_video_id, Path(args.longform_history))
    receipt = {
        "system": "V41",
        "channel": "Behind The Curtain",
        "operation": "owner-authorized immediate launch; daily 20:00 America/New_York schedule remains active",
        "short": short,
        "documentary": documentary,
        "completed_at_utc": iso_z(utc_now()),
    }
    atomic_json(Path("state/v41_immediate_release_receipt.json"), receipt)
    print(f"[V41 NOW ALL COMPLETE] {json.dumps(receipt, ensure_ascii=False, sort_keys=True)}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

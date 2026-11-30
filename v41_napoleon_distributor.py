#!/usr/bin/env python3
"""V41 distribution adapter for Behind The Curtain NAPOLEON Shorts.

One approved 30-second MP4 is scheduled to the isolated Behind The Curtain
TikTok channel (through Buffer) and to the configured Facebook Page as a Reel.
The platform-native schedulers receive the same UTC release instant.

V41 remains the operating and production system. NAPOLEON is only the Shorts format.
This adapter intentionally does not render or replace V41 content. Only pre-approved queue items
with fixed SHA-256 checksums are eligible for public distribution.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import requests

from v41_publication_guard import assert_v41_napoleon_distribution

UTC = dt.timezone.utc
EASTERN = ZoneInfo("America/New_York")
GRAPH_VERSION = os.environ.get("FB_GRAPH_VERSION", "v24.0").strip() or "v24.0"
GRAPH_URL = f"https://graph.facebook.com/{GRAPH_VERSION}"
BUFFER_URL = os.environ.get("BUFFER_GRAPHQL_URL", "https://api.buffer.com/graphql").strip()
EXCLUDED_TIKTOK_IDS = {"6b09cf518541f09ecbc5d3b2"}
EXCLUDED_NAME_TOKENS = ("lastmap", "mapstanding", "blockville", "block ville")
MIN_SCHEDULE_LEAD = dt.timedelta(minutes=10)
FIRST_RELEASE_UTC = dt.datetime(2026, 12, 1, 1, 0, tzinfo=UTC)


def utc_now() -> dt.datetime:
    return dt.datetime.now(UTC)


def parse_utc(value: str) -> dt.datetime:
    parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError(f"Timestamp must include a UTC offset: {value}")
    return parsed.astimezone(UTC)


def iso_z(value: dt.datetime) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def load_json(path: Path, fallback: Any | None = None) -> Any:
    if not path.exists():
        if fallback is not None:
            return fallback
        raise FileNotFoundError(path)
    return json.loads(path.read_text(encoding="utf-8"))


def atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def check_response(resp: requests.Response, label: str) -> dict[str, Any]:
    try:
        data = resp.json()
    except Exception:
        data = {"raw": resp.text[:500]}
    if resp.status_code >= 400 or data.get("error"):
        raise RuntimeError(f"{label} failed ({resp.status_code}): {data}")
    return data


def buffer_gql(query: str, variables: dict[str, Any] | None = None) -> dict[str, Any]:
    api_key = os.environ.get("BUFFER_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("BUFFER_API_KEY is not configured")
    resp = requests.post(
        BUFFER_URL,
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json={"query": query, "variables": variables or {}},
        timeout=75,
    )
    try:
        body = resp.json()
    except Exception:
        body = {"raw": resp.text[:500]}
    if not resp.ok or body.get("errors"):
        raise RuntimeError(f"Buffer GraphQL failed ({resp.status_code}): {body}")
    return body.get("data") or {}


def find_btc_tiktok_channel() -> tuple[str, str, str]:
    """Return organization id, channel id and display name with hard isolation."""
    override = os.environ.get("BUFFER_BTC_TIKTOK_CHANNEL_ID", "").strip()
    data = buffer_gql("query { account { organizations { id name } } }")
    organizations = ((data.get("account") or {}).get("organizations")) or []
    candidates: list[tuple[str, dict[str, Any]]] = []
    for org in organizations:
        channels = buffer_gql(
            """
            query NapoleonChannels($orgId: OrganizationId!) {
              channels(input: { organizationId: $orgId }) {
                id name displayName service isDisconnected
              }
            }
            """,
            {"orgId": org["id"]},
        ).get("channels") or []
        for channel in channels:
            cid = str(channel.get("id") or "")
            cname = f"{channel.get('name', '')} {channel.get('displayName', '')}".lower()
            if str(channel.get("service", "")).lower() != "tiktok" or channel.get("isDisconnected"):
                continue
            if cid in EXCLUDED_TIKTOK_IDS or any(token in cname for token in EXCLUDED_NAME_TOKENS):
                continue
            candidates.append((str(org["id"]), channel))
    if override:
        if override in EXCLUDED_TIKTOK_IDS:
            raise RuntimeError("Configured TikTok channel is on the permanent exclusion list")
        for org_id, channel in candidates:
            if str(channel.get("id")) == override:
                return org_id, override, str(channel.get("displayName") or channel.get("name") or "Behind The Curtain")
        raise RuntimeError("BUFFER_BTC_TIKTOK_CHANNEL_ID is not a connected eligible TikTok channel")
    if not candidates:
        raise RuntimeError("No eligible Behind The Curtain TikTok channel is connected in Buffer")
    for org_id, channel in candidates:
        name = f"{channel.get('name', '')} {channel.get('displayName', '')}".lower()
        if any(token in name for token in ("curtain", "btc", "declassified", "archive", "secret")):
            return org_id, str(channel["id"]), str(channel.get("displayName") or channel.get("name") or "Behind The Curtain")
    if len(candidates) != 1:
        raise RuntimeError("Multiple eligible TikTok channels found; explicit channel secret is required")
    org_id, channel = candidates[0]
    return org_id, str(channel["id"]), str(channel.get("displayName") or channel.get("name") or "Behind The Curtain")


def schedule_tiktok(channel_id: str, asset_url: str, caption: str, release_at: dt.datetime) -> dict[str, Any]:
    assert_v41_napoleon_distribution("tiktok")
    post_input = {
        "text": caption,
        "channelId": channel_id,
        "schedulingType": "automatic",
        "mode": "customScheduled",
        "dueAt": iso_z(release_at),
        "assets": [{"video": {"url": asset_url, "metadata": {"thumbnailOffset": 0}}}],
    }
    result = (buffer_gql(
        """
        mutation NapoleonTikTok($input: CreatePostInput!) {
          createPost(input: $input) {
            __typename
            ... on PostActionSuccess { post { id status dueAt } }
            ... on MutationError { message }
          }
        }
        """,
        {"input": post_input},
    ).get("createPost")) or {}
    if result.get("__typename") != "PostActionSuccess" or not result.get("post"):
        raise RuntimeError(f"Buffer rejected NAPOLEON TikTok schedule: {result}")
    post = result["post"]
    if parse_utc(str(post["dueAt"])) != release_at.astimezone(UTC):
        raise RuntimeError(f"Buffer returned wrong dueAt: {post.get('dueAt')}")
    if str(post.get("status", "")).lower() not in {"scheduled", "sending", "sent"}:
        raise RuntimeError(f"Buffer returned unexpected status: {post.get('status')}")
    return {"post_id": str(post["id"]), "status": str(post["status"]), "due_at": str(post["dueAt"])}


def query_buffer_post(org_id: str, channel_id: str, post_id: str) -> dict[str, Any] | None:
    result = buffer_gql(
        """
        query NapoleonPostStatus($orgId: OrganizationId!, $channelIds: [ChannelId!]) {
          posts(first: 25, input: {
            organizationId: $orgId,
            filter: { channelIds: $channelIds, status: [scheduled, sending, sent, error] },
            sort: [{ field: createdAt, direction: desc }]
          }) {
            edges { node { id status dueAt sentAt externalLink } }
          }
        }
        """,
        {"orgId": org_id, "channelIds": [channel_id]},
    )
    for edge in ((result.get("posts") or {}).get("edges")) or []:
        node = edge.get("node") or {}
        if str(node.get("id")) == str(post_id):
            return node
    return None


def facebook_credentials() -> tuple[str, str]:
    page_id = os.environ.get("FB_PAGE_ID", "").strip()
    token = os.environ.get("FB_PAGE_ACCESS_TOKEN", "").strip()
    if not page_id or not token:
        raise RuntimeError("FB_PAGE_ID / FB_PAGE_ACCESS_TOKEN are not configured")
    return page_id, token


def schedule_facebook_reel(video_path: Path, title: str, description: str, release_at: dt.datetime) -> dict[str, Any]:
    assert_v41_napoleon_distribution("facebook_reel")
    page_id, token = facebook_credentials()
    start = requests.post(
        f"{GRAPH_URL}/{page_id}/video_reels",
        data={"upload_phase": "start", "access_token": token},
        timeout=75,
    )
    started = check_response(start, "Facebook Reel start")
    video_id = str(started["video_id"])
    upload_url = started.get("upload_url") or f"https://rupload.facebook.com/video-upload/{GRAPH_VERSION}/{video_id}"
    size = video_path.stat().st_size
    with video_path.open("rb") as handle:
        uploaded = requests.post(
            upload_url,
            headers={
                "Authorization": f"OAuth {token}",
                "offset": "0",
                "file_size": str(size),
                "Content-Type": "application/octet-stream",
            },
            data=handle,
            timeout=360,
        )
    check_response(uploaded, "Facebook Reel upload")
    finished = requests.post(
        f"{GRAPH_URL}/{page_id}/video_reels",
        data={
            "upload_phase": "finish",
            "video_id": video_id,
            "video_state": "SCHEDULED",
            "scheduled_publish_time": str(int(release_at.timestamp())),
            "title": title[:255],
            "description": description[:2050],
            "access_token": token,
        },
        timeout=150,
    )
    finish_data = check_response(finished, "Facebook Reel finish")
    if finish_data.get("success") is False:
        raise RuntimeError(f"Facebook did not accept scheduled Reel: {finish_data}")
    return {
        "video_id": video_id,
        "status": "scheduled",
        "scheduled_publish_time": int(release_at.timestamp()),
        "finish_response": {k: v for k, v in finish_data.items() if k not in {"access_token"}},
    }


def query_facebook_reel(video_id: str) -> dict[str, Any]:
    _, token = facebook_credentials()
    resp = requests.get(
        f"{GRAPH_URL}/{video_id}",
        params={"fields": "id,status,permalink_url", "access_token": token},
        timeout=60,
    )
    return check_response(resp, "Facebook Reel verification")


def download_and_verify(item: dict[str, Any], work_dir: Path) -> tuple[Path, dict[str, Any]]:
    work_dir.mkdir(parents=True, exist_ok=True)
    target = work_dir / str(item["asset_filename"])
    with requests.get(str(item["asset_url"]), stream=True, allow_redirects=True, timeout=180) as resp:
        resp.raise_for_status()
        with target.open("wb") as out:
            for chunk in resp.iter_content(1024 * 1024):
                if chunk:
                    out.write(chunk)
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    if digest != str(item["sha256"]):
        raise RuntimeError(f"Asset SHA-256 mismatch: {digest}")
    if shutil.which("ffprobe"):
        probe = subprocess.run(
            [
                "ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0",
                "-show_entries", "stream=width,height,r_frame_rate,nb_read_frames:format=duration",
                "-of", "json", str(target),
            ],
            check=True,
            text=True,
            capture_output=True,
        )
        metadata = json.loads(probe.stdout)
        stream = metadata["streams"][0]
        duration = float(metadata["format"]["duration"])
        frames = int(stream.get("nb_read_frames") or 0)
        num, den = (int(v) for v in str(stream["r_frame_rate"]).split("/"))
        fps = num / den
        width, height = int(stream["width"]), int(stream["height"])
    else:
        # Local agent sandboxes do not always ship ffprobe. OpenCV provides an
        # independent metadata path; GitHub's ubuntu runner normally uses ffprobe.
        import cv2
        capture = cv2.VideoCapture(str(target))
        if not capture.isOpened():
            raise RuntimeError("Approved MP4 could not be opened for QA")
        width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
        fps = float(capture.get(cv2.CAP_PROP_FPS))
        frames = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        capture.release()
        duration = frames / fps
    expected = {
        "duration": float(item["duration_seconds"]),
        "width": int(item["width"]),
        "height": int(item["height"]),
        "fps": float(item["fps"]),
        "frames": int(item["frames"]),
    }
    actual = {"duration": duration, "width": width, "height": height, "fps": fps, "frames": frames}
    if abs(actual["duration"] - expected["duration"]) > 0.05:
        raise RuntimeError(f"Asset duration is not 30.0 seconds: {actual['duration']}")
    for key in ("width", "height", "frames"):
        if actual[key] != expected[key]:
            raise RuntimeError(f"Asset {key} mismatch: {actual[key]} != {expected[key]}")
    if abs(actual["fps"] - expected["fps"]) > 0.01:
        raise RuntimeError(f"Asset FPS mismatch: {actual['fps']}")
    return target, {"sha256": digest, "bytes": target.stat().st_size, **actual}


def validate_release(item: dict[str, Any], now: dt.datetime) -> dt.datetime:
    release_at = parse_utc(str(item["release_at_utc"]))
    if release_at < FIRST_RELEASE_UTC:
        raise RuntimeError("NAPOLEON release precedes the owner-approved start")
    eastern = release_at.astimezone(EASTERN)
    if (eastern.hour, eastern.minute, eastern.second) != (20, 0, 0):
        raise RuntimeError(f"Release is not 20:00 America/New_York: {eastern.isoformat()}")
    if release_at - now <= MIN_SCHEDULE_LEAD:
        raise RuntimeError(f"Release must be scheduled more than 10 minutes ahead: {release_at.isoformat()}")
    qa = item.get("qa") or {}
    approved = bool(qa.get("private_review_passed") or qa.get("auto_qa_passed"))
    if not approved or qa.get("rejected_v2_used"):
        raise RuntimeError("Queue item is not an approved/QA-passed V41 NAPOLEON asset")
    return release_at


def select_item(queue: dict[str, Any], ledger: dict[str, Any], requested: str) -> dict[str, Any]:
    items = list(queue.get("items") or [])
    if requested:
        target = parse_utc(requested)
        for item in items:
            if parse_utc(str(item["release_at_utc"])) == target:
                return item
        raise RuntimeError(f"No approved queue item exists for {requested}")
    entries = ledger.get("entries") or {}
    candidates = []
    for item in items:
        entry = entries.get(str(item.get("content_id")), {})
        tt_done = str((entry.get("tiktok") or {}).get("status", "")).lower() in {"scheduled", "sending", "sent"}
        fb_done = str((entry.get("facebook") or {}).get("status", "")).lower() in {"scheduled", "published"}
        if not (tt_done and fb_done):
            candidates.append(item)
    if not candidates:
        raise SystemExit("No pending approved NAPOLEON queue item; nothing was published.")
    return min(candidates, key=lambda x: parse_utc(str(x["release_at_utc"])))


def save_error(ledger_path: Path, ledger: dict[str, Any], entry: dict[str, Any], exc: Exception) -> None:
    entry["last_error"] = {"at_utc": iso_z(utc_now()), "message": str(exc)[:1000]}
    atomic_json(ledger_path, ledger)


def verify_due_entries(ledger_path: Path, ledger: dict[str, Any]) -> int:
    """Read platform state after a release and persist live URLs/statuses."""
    now = utc_now()
    due = [
        entry for entry in (ledger.get("entries") or {}).values()
        if parse_utc(str(entry["release_at_utc"])) <= now
        and (
            str((entry.get("tiktok") or {}).get("status", "")).lower() not in {"sent"}
            or str((entry.get("facebook") or {}).get("status", "")).lower() not in {"published"}
        )
    ]
    if not due:
        print("[NAPOLEON LIVE VERIFY] No released item is awaiting verification.")
        return 0
    org_id, channel_id, channel_name = find_btc_tiktok_channel()
    page_id, token = facebook_credentials()
    page = check_response(requests.get(
        f"{GRAPH_URL}/{page_id}",
        params={"fields": "id,name", "access_token": token},
        timeout=60,
    ), "Facebook Page credential check")
    print(f"[NAPOLEON LIVE VERIFY ROUTE] TikTok={channel_name}; Facebook={page.get('name', 'Page')}")
    failed = False
    for entry in due:
        content_id = str(entry["content_id"])
        try:
            post_id = str((entry.get("tiktok") or {}).get("post_id") or "")
            if post_id:
                status = query_buffer_post(org_id, channel_id, post_id)
                if status:
                    state = str(status.get("status") or "").lower()
                    entry["tiktok"]["verification"] = status
                    entry["tiktok"]["status"] = state
                    entry["tiktok"]["verified_at_utc"] = iso_z(now)
                    print(f"[NAPOLEON TIKTOK LIVE VERIFY] content={content_id} status={state} link={status.get('externalLink')}")
                    failed = failed or state == "error"
                else:
                    raise RuntimeError(f"Buffer post {post_id} was not returned")
        except Exception as exc:
            entry.setdefault("verification_warnings", []).append({"platform": "tiktok", "at_utc": iso_z(now), "message": str(exc)[:500]})
            print(f"[NAPOLEON TIKTOK LIVE VERIFY WARN] content={content_id} {exc}")
            failed = True
        try:
            video_id = str((entry.get("facebook") or {}).get("video_id") or "")
            if video_id:
                status = query_facebook_reel(video_id)
                publishing = ((status.get("status") or {}).get("publishing_phase") or {})
                state = str(publishing.get("publish_status") or entry["facebook"].get("status") or "").lower()
                entry["facebook"]["verification"] = status
                entry["facebook"]["status"] = state
                entry["facebook"]["verified_at_utc"] = iso_z(now)
                permalink = status.get("permalink_url")
                if permalink:
                    entry["facebook"]["permalink_url"] = (
                        str(permalink) if str(permalink).startswith("http")
                        else f"https://www.facebook.com{permalink}"
                    )
                print(f"[NAPOLEON FACEBOOK LIVE VERIFY] content={content_id} status={state} link={entry['facebook'].get('permalink_url')}")
                failed = failed or state == "error"
        except Exception as exc:
            entry.setdefault("verification_warnings", []).append({"platform": "facebook", "at_utc": iso_z(now), "message": str(exc)[:500]})
            print(f"[NAPOLEON FACEBOOK LIVE VERIFY WARN] content={content_id} {exc}")
            failed = True
        entry["last_verified_at_utc"] = iso_z(now)
    atomic_json(ledger_path, ledger)
    if failed:
        print("[NAPOLEON LIVE VERIFY] One or more platform states need attention.", file=sys.stderr)
        return 1
    print("[NAPOLEON LIVE VERIFY] Due platform states were reconciled successfully.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--queue", default="napoleon_release_queue.json")
    parser.add_argument("--ledger", default="state/napoleon_distribution_ledger.json")
    parser.add_argument("--release-at", default="")
    parser.add_argument("--work-dir", default="")
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--verify-due", action="store_true", help="Reconcile released posts without creating content")
    args = parser.parse_args()

    queue_path = Path(args.queue)
    ledger_path = Path(args.ledger)
    queue = load_json(queue_path)
    ledger = load_json(ledger_path, {"policy": "NAPOLEON Behind The Curtain daily distribution", "entries": {}})
    ledger.setdefault("entries", {})
    if args.verify_due:
        return verify_due_entries(ledger_path, ledger)
    item = select_item(queue, ledger, args.release_at)
    now = utc_now()
    release_at = validate_release(item, now)
    content_id = str(item["content_id"])
    entry = ledger["entries"].setdefault(content_id, {
        "content_id": content_id,
        "title": item["title"],
        "release_at_utc": iso_z(release_at),
        "asset_sha256": item["sha256"],
    })

    print(f"[NAPOLEON] content={content_id}")
    print(f"[NAPOLEON] release_utc={iso_z(release_at)}")
    print(f"[NAPOLEON] release_eastern={release_at.astimezone(EASTERN).isoformat()}")

    work_root = Path(args.work_dir) if args.work_dir else Path(tempfile.mkdtemp(prefix="napoleon_"))
    try:
        video_path, media_qa = download_and_verify(item, work_root)
        print(f"[NAPOLEON QA] {json.dumps(media_qa, sort_keys=True)}")
        if args.dry_run:
            print("[NAPOLEON DRY RUN] Media and release policy passed; no network writes performed.")
            return 0

        org_id, channel_id, channel_name = find_btc_tiktok_channel()
        page_id, token = facebook_credentials()
        page_check = requests.get(
            f"{GRAPH_URL}/{page_id}",
            params={"fields": "id,name", "access_token": token},
            timeout=60,
        )
        page = check_response(page_check, "Facebook Page credential check")
        print(f"[NAPOLEON ROUTE] TikTok={channel_name} ({channel_id})")
        print(f"[NAPOLEON ROUTE] Facebook={page.get('name', 'Page')} ({page.get('id', page_id)})")
        if args.validate_only:
            print("[NAPOLEON VALIDATION] Both publishing routes and the approved asset are valid; no post created.")
            return 0

        tiktok_state = entry.get("tiktok") or {}
        if str(tiktok_state.get("status", "")).lower() not in {"scheduled", "sending", "sent"}:
            result = schedule_tiktok(channel_id, str(item["asset_url"]), str(item["caption"]), release_at)
            entry["tiktok"] = {**result, "channel_id": channel_id, "verified_at_utc": iso_z(utc_now())}
            entry.pop("last_error", None)
            atomic_json(ledger_path, ledger)
            print(f"[NAPOLEON TIKTOK SCHEDULED] post_id={result['post_id']} due={result['due_at']} status={result['status']}")
        else:
            print(f"[NAPOLEON TIKTOK SKIP] ledger status={tiktok_state.get('status')}")

        facebook_state = entry.get("facebook") or {}
        if str(facebook_state.get("status", "")).lower() not in {"scheduled", "published"}:
            result = schedule_facebook_reel(video_path, str(item["title"]), str(item["caption"]), release_at)
            entry["facebook"] = {**result, "page_id": page_id, "verified_at_utc": iso_z(utc_now())}
            entry.pop("last_error", None)
            atomic_json(ledger_path, ledger)
            print(f"[NAPOLEON FACEBOOK SCHEDULED] video_id={result['video_id']} due_epoch={result['scheduled_publish_time']}")
        else:
            print(f"[NAPOLEON FACEBOOK SKIP] ledger status={facebook_state.get('status')}")

        # Read-after-write verification. Scheduling remains successful if a platform's
        # optional read endpoint is delayed; the accepted schedule response is retained.
        try:
            post_id = str((entry.get("tiktok") or {}).get("post_id") or "")
            if post_id:
                status = query_buffer_post(org_id, channel_id, post_id)
                if status:
                    entry["tiktok"]["verification"] = status
                    entry["tiktok"]["status"] = str(status.get("status") or entry["tiktok"]["status"])
                    print(f"[NAPOLEON TIKTOK VERIFIED] {json.dumps(status, sort_keys=True)}")
        except Exception as exc:
            entry.setdefault("verification_warnings", []).append({"platform": "tiktok", "message": str(exc)[:500]})
            print(f"[NAPOLEON TIKTOK VERIFY WARN] {exc}")
        try:
            video_id = str((entry.get("facebook") or {}).get("video_id") or "")
            if video_id:
                status = query_facebook_reel(video_id)
                entry["facebook"]["verification"] = status
                publishing = ((status.get("status") or {}).get("publishing_phase") or {}).get("publish_status")
                if publishing:
                    entry["facebook"]["status"] = str(publishing)
                print(f"[NAPOLEON FACEBOOK VERIFIED] {json.dumps(status, sort_keys=True)}")
        except Exception as exc:
            entry.setdefault("verification_warnings", []).append({"platform": "facebook", "message": str(exc)[:500]})
            print(f"[NAPOLEON FACEBOOK VERIFY WARN] {exc}")
        entry["last_verified_at_utc"] = iso_z(utc_now())
        atomic_json(ledger_path, ledger)
        print("[NAPOLEON COMPLETE] Exactly one approved Short is scheduled on each platform for the same release instant.")
        return 0
    except SystemExit:
        raise
    except Exception as exc:
        save_error(ledger_path, ledger, entry, exc)
        print(f"[NAPOLEON ERROR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

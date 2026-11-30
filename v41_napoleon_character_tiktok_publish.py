#!/usr/bin/env python3
"""Publish one owner-approved V41 NAPOLEON 60s+ character video to BTC TikTok."""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path

import cv2

from tiktok_buffer_v21 import find_btc_tiktok_channel, publish_to_buffer, _wait_buffer_sent
from publisher_facebook_v21 import fb_is_configured, upload_fb_reel
from uploader_v15 import upload_video_to_youtube

UTC = dt.timezone.utc
CONFIRM = "PUBLISH_V41_NAPOLEON_CHARACTER_60S_NOW"
APPROVAL = "OWNER-APPROVED-V41-NAPOLEON-CHARACTER-60S-2026-11-30"


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def assert_authorized(confirm: str) -> None:
    if os.environ.get("V41_NAPOLEON_CHARACTER_PUBLISH_ENABLED", "") != "1":
        raise RuntimeError("V41 NAPOLEON character publication is not enabled")
    if os.environ.get("V41_NAPOLEON_CHARACTER_APPROVAL_TOKEN", "") != APPROVAL:
        raise RuntimeError("V41 NAPOLEON character approval token is missing")
    if confirm != CONFIRM:
        raise RuntimeError(f"Immediate publication requires exact confirmation: {CONFIRM}")


def validate_plan(plan: dict) -> tuple[dict, Path, dict]:
    if plan.get("created") is not True:
        raise RuntimeError(f"V41 NAPOLEON did not create an asset: {plan}")
    item = plan["item"]
    qa = item.get("qa") or {}
    required_true = ("auto_qa_passed", "character_only", "source_only_visuals")
    if any(qa.get(key) is not True for key in required_true):
        raise RuntimeError(f"V41 NAPOLEON QA flags are incomplete: {qa}")
    if qa.get("ai_generated_visuals") is not False:
        raise RuntimeError("AI-generated visuals are prohibited")
    video = Path(item["asset_local_path"])
    if not video.exists():
        raise FileNotFoundError(video)
    capture = cv2.VideoCapture(str(video))
    fps = float(capture.get(cv2.CAP_PROP_FPS))
    frames = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
    width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
    capture.release()
    duration = frames / fps
    if width != 1080 or height != 1920 or duration <= 60.0:
        raise RuntimeError(f"TikTok QA failed: {width}x{height}, {duration:.3f}s")
    manifest_path = Path(qa["source_manifest"])
    manifest = load_json(manifest_path)
    if manifest.get("ai_generated_visuals") is not False:
        raise RuntimeError("Source manifest does not prohibit AI visuals")
    if not manifest.get("fact_sources"):
        raise RuntimeError("Fact sources are missing")
    images = manifest.get("archival_images") or []
    if len(images) < 3 or any(not x.get("source_url") for x in images):
        raise RuntimeError("Every archival image must have an exact source URL")
    return item, video, {"duration_seconds": round(duration, 3), "width": width, "height": height, "fps": fps, "frames": frames}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", required=True)
    parser.add_argument("--confirm", required=True)
    parser.add_argument("--publish-now", action="store_true")
    parser.add_argument("--delay-minutes", type=int, default=0)
    parser.add_argument("--history", default="state/v41_napoleon_character_tiktok_history.json")
    parser.add_argument("--receipt", default="state/v41_napoleon_character_tiktok_receipt.json")
    args = parser.parse_args()

    raw_plan = load_json(Path(args.plan))
    if ((raw_plan.get("item") or {}).get("qa") or {}).get("story_only") is True:
        from v41_napoleon_story_publish import publish_story
        return publish_story(
            Path(args.plan), args.confirm, args.publish_now,
            Path(args.history), Path(args.receipt),
        )

    assert_authorized(args.confirm)
    item, video, media_qa = validate_plan(raw_plan)
    qa = item.get("qa") or {}
    cover_path = Path(str(qa.get("cover_path") or ""))
    if not cover_path.exists():
        raise RuntimeError("V41 episode miniature is missing")
    miniature_sha256 = sha256_file(cover_path)
    if miniature_sha256 != str(qa.get("miniature_sha256") or ""):
        raise RuntimeError("V41 episode miniature digest does not match its render plan")
    history_path = Path(args.history)
    history = load_json(history_path) if history_path.exists() else []
    reused = next((row for row in history if str(row.get("miniature_sha256") or "") == miniature_sha256), None)
    if reused:
        raise RuntimeError(
            f"[MINIATURE UNIQUENESS] Reused BTC cover blocked; already assigned to {reused.get('id')}"
        )
    channel_id, channel_name = find_btc_tiktok_channel()
    if not args.publish_now and args.delay_minutes < 10:
        raise RuntimeError("Scheduled V41 publication needs at least 10 minutes lead time")
    accepted = publish_to_buffer(
        channel_id, str(video), str(item["caption"]),
        delay_minutes=args.delay_minutes, publish_now=args.publish_now,
    )
    verified = _wait_buffer_sent(channel_id, accepted["post_id"], timeout_seconds=480) if args.publish_now else accepted
    final_status = str(verified.get("status") or accepted.get("status") or "").lower()
    if args.publish_now and final_status != "sent":
        raise RuntimeError(f"TikTok did not reach sent state: {verified}")
    if not args.publish_now and final_status not in {"scheduled", "sending"}:
        raise RuntimeError(f"TikTok did not accept the scheduled post: {verified}")

    now = dt.datetime.now(UTC)
    receipt = {
        "system": "V41 NAPOLEON character TikTok 60s+",
        "content_id": item["content_id"],
        "title": item["title"],
        "character": (item.get("qa") or {}).get("character"),
        "channel": channel_name,
        "status": final_status,
        "buffer_post_id": accepted["post_id"],
        "due_at": accepted.get("due_at"),
        "external_link": verified.get("externalLink"),
        **media_qa,
        "thumbnail_offset_ms": 0,
        "miniature_sha256": miniature_sha256,
        "miniature_unique": True,
        "visual_identity": "BTC DECLASSIFIED ARCHIVAL DOSSIER",
        "social_slot": os.environ.get("SOCIAL_SLOT", "").strip(),
        "source_only_visuals": True,
        "ai_generated_visuals": False,
        "verified_at_utc": now.isoformat(),
    }
    receipt_path = Path(args.receipt)
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    receipt_path.write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    if any(str(row.get("buffer_post_id")) == accepted["post_id"] for row in history):
        raise RuntimeError("Duplicate Buffer post id detected in V41 character history")
    history.append({
        **item["history_entry"],
        "buffer_post_id": accepted["post_id"],
        "status": final_status,
        "due_at": accepted.get("due_at"),
        "external_link": verified.get("externalLink"),
        "social_slot": os.environ.get("SOCIAL_SLOT", "").strip(),
        "accepted_at_utc": now.isoformat(),
    })
    # Persist the accepted TikTok write before attempting Facebook so a partial
    # platform outage can never cause a duplicate TikTok retry.
    history_path.parent.mkdir(parents=True, exist_ok=True)
    history_path.write_text(json.dumps(history[-5000:], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    crosspost = os.environ.get("SOCIAL_CROSSPOST_FACEBOOK", "0").strip().lower() in {"1", "true", "yes", "on"}
    if crosspost:
        if not args.publish_now:
            raise RuntimeError("Unified BTC Facebook cross-post requires immediate slot publication")
        if not fb_is_configured():
            raise RuntimeError("BTC Facebook credentials are missing")
        fb_reel_id = upload_fb_reel(video, item["title"], str(item["caption"]), thumb_path=cover_path)
        if not fb_reel_id:
            raise RuntimeError("BTC Facebook Reel returned no id")
        receipt["facebook_reel_id"] = str(fb_reel_id)
        receipt["crossposted_same_asset"] = True
        receipt["system"] = "V41 NAPOLEON unified TikTok + Facebook social episode"
        history[-1]["facebook_reel_id"] = str(fb_reel_id)
        history[-1]["crossposted_same_asset"] = True
        history_path.write_text(json.dumps(history[-5000:], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        receipt_path.write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"[BTC SOCIAL CROSS-POST LIVE] TikTok={accepted['post_id']} Facebook={fb_reel_id}", flush=True)

    youtube_crosspost = os.environ.get("SOCIAL_CROSSPOST_YOUTUBE", "0").strip().lower() in {"1", "true", "yes", "on"}
    if youtube_crosspost:
        if not args.publish_now:
            raise RuntimeError("Unified BTC YouTube cross-post requires immediate slot publication")
        short_title = str(item.get("title") or "Behind The Curtain").strip()
        if "#shorts" not in short_title.lower():
            short_title = f"{short_title} #Shorts"
        youtube_id = upload_video_to_youtube(
            str(video),
            title=short_title,
            description=f"{item['caption']}\n\n#BehindTheCurtain #History #Shorts",
            tags=["behind the curtain", "history shorts", "declassified", "napoleon", "shorts"],
            privacy="public",
            thumbnail_path=str(cover_path),
            publish_at=None,
        )
        receipt["youtube_short_id"] = str(youtube_id)
        receipt["youtube_url"] = f"https://www.youtube.com/shorts/{youtube_id}"
        receipt["crossposted_same_asset"] = True
        receipt["system"] = "V41 NAPOLEON unified YouTube + Facebook + TikTok social episode"
        history[-1]["youtube_short_id"] = str(youtube_id)
        history[-1]["crossposted_same_asset"] = True
        history_path.write_text(json.dumps(history[-5000:], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        receipt_path.write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(
            f"[BTC THREE-PLATFORM LIVE] YouTube={youtube_id} "
            f"Facebook={receipt.get('facebook_reel_id')} TikTok={accepted['post_id']}",
            flush=True,
        )

    print(f"[V41 NAPOLEON CHARACTER {final_status.upper()}] {json.dumps(receipt, ensure_ascii=False, sort_keys=True)}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

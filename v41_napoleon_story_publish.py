#!/usr/bin/env python3
"""Publish one V41 NAPOLEON sourced story to BTC TikTok and Facebook Reels.

The story stream is deliberately event-first, uses no person profiles and renders no
visible cover card into the story.

Shorts on THREE platforms with their official specs (owner, 2026-12-01: "Facebook, TikTok,
YouTube — give each one its official specs; disable the long-form"): ``platform_specs.py``
holds the official numbers, the master is checked against every surface before anything goes
out, and each platform receives its own packaging (TikTok: cover in frame 0 + thumbnailOffset 0;
Facebook Reels: story plus optional book ending; YouTube Shorts: same + the official 1080x1920
custom thumbnail rendered from the SAME cover idea).  YouTube is a scoped owner switch with a
daily cap sized for the API quota; a YouTube failure never touches the live TikTok/Facebook story.

Cover images (owner, 2026-12-01: "add AI, but keep the method"): the generated idea may use an
AI-generated period photograph instead of the sourced archival photo; it goes through the identical
red treatment, paper, frame and big name, so the miniature keeps its identity.

Owner correction (2026-12-01): no book at all on TikTok. TikTok receives the original
story and unchanged caption; YouTube Shorts alone receive the narrated book
card after the story and the purchase link in the description. TikTok and Facebook stay
untouched. If card rendering fails, the story still ships without it and the run reports the failure.

TikTok ONE-FRAME clean cover (owner-approved 2026-12-01): the TikTok copy may carry
the "Sunny Day" clean cover (real image + thin frame + big name only) in exactly ONE
frame at 0.00 s and is posted with Buffer ``thumbnailOffset = 0`` (ms), so the
profile grid shows the cover while viewers go straight into the live story and
sound from second 0.  Facebook Reels receives the original story without the book ending.

Second TikTok channel (owner, 2026-12-01): ``--tiktok-channel secondary`` publishes a NEW story
(never a topic already used by the primary channel) to the second TikTok channel only, every
4 hours at a random minute (``napoleon_channel2_schedule.py``).  It fails closed unless the owner
switch + token and the Buffer channel id (``BUFFER_BTC_TIKTOK_CHANNEL_2_ID``) are provided.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
from zoneinfo import ZoneInfo

import cv2

from publisher_facebook_v21 import fb_is_configured, upload_fb_reel
from tiktok_buffer_v21 import find_btc_tiktok_channel, publish_to_buffer, _wait_buffer_sent, _buffer_gql
from tiktok_oneframe_cover import ONEFRAME_THUMBNAIL_OFFSET_MS, prepare_tiktok_oneframe_asset
from napoleon_pulse_schedule import too_soon as pulse_too_soon, parse_utc as pulse_parse_utc
from book_endcard import book_footer, endcard_summary
from platform_specs import check_all as check_platform_specs, check_youtube_thumbnail, youtube_description, youtube_tags, youtube_title

UTC = dt.timezone.utc
PACIFIC = ZoneInfo("America/Los_Angeles")      # YouTube Data API quota resets at midnight Pacific
PRODUCTION_SYSTEM = "NAPOLEON VVS"
CONFIRM = "PUBLISH_V41_NAPOLEON_STORY_60S_NOW"
APPROVAL = "OWNER-APPROVED-V41-NAPOLEON-STORIES-TIKTOK-FACEBOOK-NO-MINIATURE-2026-11-24"
LEGACY_CONFIRM = "PUBLISH_V41_NAPOLEON_CHARACTER_60S_NOW"
LEGACY_APPROVAL = "OWNER-APPROVED-V41-NAPOLEON-CHARACTER-60S-2026-11-30"
ONEFRAME_ENABLED_ENV = "V41_NAPOLEON_TIKTOK_ONEFRAME_COVER_ENABLED"
ONEFRAME_APPROVAL_TOKEN_ENV = "V41_NAPOLEON_TIKTOK_ONEFRAME_COVER_APPROVAL_TOKEN"
ONEFRAME_APPROVAL = "OWNER-APPROVED-TIKTOK-ONEFRAME-CLEAN-COVER-2026-12-01"
# Second TikTok channel (owner, 2026-12-01): a different story every 4 hours at a random minute.
CHANNEL2_ENABLED_ENV = "V41_NAPOLEON_TIKTOK_CHANNEL2_ENABLED"
CHANNEL2_APPROVAL_TOKEN_ENV = "V41_NAPOLEON_TIKTOK_CHANNEL2_APPROVAL_TOKEN"
CHANNEL2_APPROVAL = "OWNER-APPROVED-SECOND-TIKTOK-CHANNEL-2026-12-01"
CHANNEL2_ID_ENV = "BUFFER_BTC_TIKTOK_CHANNEL_2_ID"
CHANNEL2_NAME_ENV = "BUFFER_BTC_TIKTOK_CHANNEL_2_NAME"   # alternative: the @handle / display name
EXCLUDED_TIKTOK_IDS = {"6b09cf518541f09ecbc5d3b2"}  # never @lastmapstanding
# YouTube Shorts on the endless pulse (owner, 2026-12-01: "shorts on Facebook, TikTok, YouTube; official specs; long-form off").
YOUTUBE_ENABLED_ENV = "V41_NAPOLEON_YOUTUBE_SHORTS_ENABLED"
YOUTUBE_TOKEN_ENV = "V41_NAPOLEON_YOUTUBE_SHORTS_APPROVAL_TOKEN"
YOUTUBE_APPROVAL = "OWNER-APPROVED-V41-NAPOLEON-YOUTUBE-SHORTS-OFFICIAL-SPECS-2026-12-01"
YOUTUBE_DAILY_CAP_ENV = "V41_NAPOLEON_YOUTUBE_SHORTS_DAILY_CAP"
YOUTUBE_DAILY_CAP_DEFAULT = 5          # 5 × ~1,700 units (insert 1,600 + thumbnail + polls) < 10,000/day; the long-form is disabled
YOUTUBE_THUMBNAIL_NAME = "youtube_short_thumbnail_1080x1920.jpg"
# AI images for the generated covers (owner, 2026-12-01: "add AI, but keep the method").
COVER_AI_ENABLED_ENV = "V41_NAPOLEON_COVER_AI_IMAGES_ENABLED"
COVER_AI_TOKEN_ENV = "V41_NAPOLEON_COVER_AI_IMAGES_APPROVAL_TOKEN"
COVER_AI_APPROVAL = "OWNER-APPROVED-COVER-AI-IMAGES-KEEP-STYLE-2026-12-01"
# The owner's book at the end of every story (owner, 2026-12-01: "add my book, only shown at the end so they buy it").
BOOK_ENDCARD_ENABLED_ENV = "V41_NAPOLEON_BOOK_ENDCARD_ENABLED"
BOOK_ENDCARD_TOKEN_ENV = "V41_NAPOLEON_BOOK_ENDCARD_APPROVAL_TOKEN"
BOOK_ENDCARD_APPROVAL = "OWNER-APPROVED-BOOK-ENDCARD-END-ONLY-2026-12-01"
# Endless pulse (owner, 2026-12-01): never two stories closer than this, whatever the workflow.
MIN_INTERVAL_ENV = "NAPOLEON_MIN_PUBLISH_INTERVAL_HOURS"
MIN_INTERVAL_DEFAULT_HOURS = 4.0


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def oneframe_cover_authorized() -> bool:
    """Owner switch + token for the TikTok-only one-frame clean cover."""
    return (
        os.environ.get(ONEFRAME_ENABLED_ENV, "").strip() == "1"
        and os.environ.get(ONEFRAME_APPROVAL_TOKEN_ENV, "").strip() == ONEFRAME_APPROVAL
    )


def min_publish_interval_hours() -> float:
    """Minimum hours between two stories (env override; 0/empty disables the guard)."""
    raw = os.environ.get(MIN_INTERVAL_ENV, "").strip()
    if not raw:
        return MIN_INTERVAL_DEFAULT_HOURS
    try:
        return max(0.0, float(raw))
    except ValueError:
        return MIN_INTERVAL_DEFAULT_HOURS


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def used_cover_hashes(history: list[dict]) -> tuple[set[str], set[str]]:
    """(photo sha256 set, rendered-cover sha256 set) of every miniature already published."""
    photos = {str(row.get("tiktok_cover_photo_sha256") or "") for row in history or ()} - {""}
    covers = {str(row.get("tiktok_cover_sha256") or "") for row in history or ()} - {""}
    return photos, covers


def cover_ai_authorized() -> bool:
    """Scoped owner switch + token allowing AI-generated period photos as cover images."""
    return (
        os.environ.get(COVER_AI_ENABLED_ENV, "").strip() == "1"
        and os.environ.get(COVER_AI_TOKEN_ENV, "").strip() == COVER_AI_APPROVAL
    )


def youtube_shorts_authorized() -> bool:
    """Scoped owner switch + token for YouTube Shorts on the endless pulse."""
    return (
        os.environ.get(YOUTUBE_ENABLED_ENV, "").strip() == "1"
        and os.environ.get(YOUTUBE_TOKEN_ENV, "").strip() == YOUTUBE_APPROVAL
    )


def youtube_daily_cap() -> int:
    raw = os.environ.get(YOUTUBE_DAILY_CAP_ENV, "").strip()
    if not raw:
        return YOUTUBE_DAILY_CAP_DEFAULT
    try:
        return max(0, int(raw))
    except ValueError:
        return YOUTUBE_DAILY_CAP_DEFAULT


def youtube_shorts_published_today(history: list[dict], now_utc: dt.datetime | None = None) -> int:
    """Shorts already uploaded in the current YouTube quota day (midnight Pacific)."""
    now = now_utc or dt.datetime.now(UTC)
    now = now if now.tzinfo else now.replace(tzinfo=UTC)
    today = now.astimezone(PACIFIC).date()
    count = 0
    for row in history or []:
        if not row.get("youtube_video_id"):
            continue
        stamp = pulse_parse_utc(str(row.get("accepted_at_utc") or ""))
        if stamp and stamp.astimezone(PACIFIC).date() == today:
            count += 1
    return count


def youtube_shorts_published_today_by_kind(history: list[dict], now_utc: dt.datetime | None = None,
                                             peak: bool = False) -> int:
    """Count peak or non-peak Shorts to reserve two daily quota slots for meal peaks."""
    now = now_utc or dt.datetime.now(UTC)
    now = now if now.tzinfo else now.replace(tzinfo=UTC)
    today = now.astimezone(PACIFIC).date()
    count = 0
    for row in history or []:
        if not row.get("youtube_video_id"):
            continue
        stamp = pulse_parse_utc(str(row.get("accepted_at_utc") or ""))
        is_today = bool(stamp and stamp.astimezone(PACIFIC).date() == today)
        is_peak = str(row.get("publication_kind") or "").startswith("peak_")
        if is_today and is_peak == peak:
            count += 1
    return count


def youtube_short_skip_reason(history: list[dict], now_utc: dt.datetime | None = None,
                              publication_kind: str = "random", cap: int | None = None) -> str:
    """Keep the hard daily cap and reserve two of its slots for the daily meal peaks."""
    cap = youtube_daily_cap() if cap is None else max(0, int(cap))
    if youtube_shorts_published_today(history, now_utc) >= cap:
        return f"{cap} YouTube Shorts already published in this quota day (midnight Pacific)"
    if not str(publication_kind or "").startswith("peak_"):
        regular_count = youtube_shorts_published_today_by_kind(history, now_utc, peak=False)
        regular_limit = max(0, cap - 2)
        if regular_count >= regular_limit:
            return f"YouTube quota slot reserved for lunch/dinner peaks; non-peak cap is {regular_limit} per Pacific quota day"
    return ""


def render_youtube_thumbnail(oneframe_report: dict, name: str, out_path: Path) -> Path:
    """The official 1080x1920 custom thumbnail, rendered from the SAME cover idea and the SAME image."""
    from cover_ideas import CoverIdea, render_idea_cover

    cover = oneframe_report.get("cover") or {}
    idea = CoverIdea(**cover["idea"]) if cover.get("idea") else None
    if idea is None:
        raise RuntimeError("the cover was not generated from an idea; no official YouTube thumbnail can be derived")
    photo = Path(str(oneframe_report.get("photo_path") or ""))
    if not photo.exists():
        raise RuntimeError(f"cover image missing: {photo}")
    report = render_idea_cover(photo, name or str(cover.get("name") or ""), out_path, idea)
    check_youtube_thumbnail(out_path)
    return Path(report["cover_path"])


def publish_youtube_short(item: dict, video: Path, thumbnail: Path) -> dict:
    """Upload the YouTube-only story + book end card as a public Short with its official thumbnail."""
    from googleapiclient.http import MediaFileUpload
    from uploader_v15 import _set_thumbnail_with_shorts_guarantee
    from v41_youtube_longform_uploader import verify_btc_channel, youtube_service

    yt = youtube_service()
    channel = verify_btc_channel(yt)                       # Behind The Curtain only, verified before any write
    topic = str((item.get("qa") or {}).get("story_topic") or "").strip()
    title = youtube_title(str(item.get("title") or topic or "Behind The Curtain"))
    description = youtube_description(str(item.get("caption") or "") + (book_footer() if book_endcard_authorized() else ""), topic)
    tags = youtube_tags(topic)
    body = {
        "snippet": {"title": title, "description": description, "tags": tags, "categoryId": "27",
                    "defaultLanguage": "en", "defaultAudioLanguage": "en"},
        "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False},
    }
    media = MediaFileUpload(str(video), mimetype="video/mp4", chunksize=8 * 1024 * 1024, resumable=True)
    request = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            print(f"[YOUTUBE SHORT UPLOAD] {int(status.progress() * 100)}%", flush=True)
    video_id = str(response["id"])
    thumbnail_set = _set_thumbnail_with_shorts_guarantee(yt, video_id, str(thumbnail), is_short=True)
    print(f"[YOUTUBE SHORT LIVE] https://www.youtube.com/shorts/{video_id} thumbnail_set={thumbnail_set}", flush=True)
    multilingual = {"status": "skipped", "reason": "not_attempted"}
    try:
        from youtube_multilingual_delivery import prepare_language_assets
        item_for_multilang = dict(item)
        item_for_multilang["asset_local_path"] = str(video)
        item_for_multilang["youtube_description"] = description
        multilingual = prepare_language_assets(item_for_multilang, video.parent / "multilingual_assets" / video_id, video_id, yt)
        print(f"[YOUTUBE LANGUAGES] {multilingual.get('status')} langs={multilingual.get('languages', [])} "
              f"caption_tracks={len(multilingual.get('caption_tracks', []))} dubbed_tracks_attached={multilingual.get('dub_tracks_attached', False)}", flush=True)
    except Exception as exc:
        multilingual = {"status": "partial_or_failed", "error": str(exc)[:400]}
        print(f"::warning title=YOUTUBE MULTILINGUAL ASSETS::{str(exc)[:250]}", flush=True)
    return {
        "youtube_video_id": video_id,
        "youtube_url": f"https://www.youtube.com/shorts/{video_id}",
        "youtube_channel_id": channel.get("id"),
        "youtube_channel_title": channel.get("title"),
        "youtube_title": title,
        "youtube_thumbnail": str(thumbnail),
        "youtube_thumbnail_set": bool(thumbnail_set),
        "youtube_multilingual": multilingual,
    }


def book_endcard_authorized() -> bool:
    """Scoped owner switch + token for the YouTube-only book end card."""
    return (
        os.environ.get(BOOK_ENDCARD_ENABLED_ENV, "").strip() == "1"
        and os.environ.get(BOOK_ENDCARD_TOKEN_ENV, "").strip() == BOOK_ENDCARD_APPROVAL
    )


def with_youtube_book_endcard(video: Path, media_qa: dict, work_dir: Path) -> tuple[Path, dict, dict]:
    """Append the book card to a YouTube-only copy; TikTok and Facebook keep the master story."""
    from book_endcard import prepare_book_endcards

    try:
        prepared = prepare_book_endcards(video, work_dir, media_qa)
        return Path(prepared["youtube"]["video"]), prepared["youtube_media_qa"], prepared
    except Exception as exc:                                # fail closed on YouTube; never silently omit the required book card
        print(f"::error title=YOUTUBE BOOK END CARD NOT APPENDED::{str(exc)[:300]}", flush=True)
        return video, dict(media_qa or {}), {"status": "failed", "error": str(exc)[:1500],
                                             "tiktok": {"status": "not_shown"},
                                             "facebook": {"status": "not_shown"}}


def recent_cover_ideas(history: list[dict], count: int = 3) -> list[dict]:
    """The generated ideas of the last ``count`` covers: a new idea must never be close to them."""
    ideas = [row.get("tiktok_cover_idea") for row in history or [] if isinstance(row.get("tiktok_cover_idea"), dict)]
    return ideas[-count:]


def build_tiktok_asset(item: dict, video: Path, enabled: bool,
                       exclude_photo_sha256: set[str] | None = None,
                       exclude_cover_sha256: set[str] | None = None,
                       cover_seed: str = "", avoid_ideas: list[dict] | None = None,
                       ai_images: bool = False) -> tuple[Path, int | None, dict | None]:
    """Return the TikTok upload path, its Buffer thumbnailOffset (ms) and the one-frame report.

    enabled=False keeps the legacy no-miniature behaviour: the master story with no
    thumbnail metadata, so TikTok picks its own cover.  Owner policy (2026-12-01):
    every NEW video gets a NEW miniature, so the real images and the rendered covers
    of older stories are passed as exclusions.
    """
    if not enabled:
        return video, None, None
    tiktok_video, report = prepare_tiktok_oneframe_asset(
        item, video, work_dir=video.parent / "tiktok_oneframe",
        exclude_photo_sha256=exclude_photo_sha256, exclude_cover_sha256=exclude_cover_sha256,
        cover_seed=cover_seed, avoid_ideas=avoid_ideas, ai_images=ai_images,
    )
    return tiktok_video, ONEFRAME_THUMBNAIL_OFFSET_MS, report


def assert_authorized(confirm: str) -> None:
    story_authorized = (
        os.environ.get("V41_NAPOLEON_STORY_PUBLISH_ENABLED", "") == "1"
        and os.environ.get("V41_NAPOLEON_STORY_APPROVAL_TOKEN", "") == APPROVAL
        and confirm == CONFIRM
    )
    # Compatibility bridge for the already-authorized social workflow. It uses
    # the old variable names, but the validated plan must still be story-only,
    # no-miniature, and TikTok/Facebook-only before either platform is touched.
    legacy_authorized = (
        os.environ.get("V41_NAPOLEON_CHARACTER_PUBLISH_ENABLED", "") == "1"
        and os.environ.get("V41_NAPOLEON_CHARACTER_APPROVAL_TOKEN", "") == LEGACY_APPROVAL
        and confirm == LEGACY_CONFIRM
    )
    if not (story_authorized or legacy_authorized):
        raise RuntimeError("V41 NAPOLEON story publication approval is missing or invalid")


def validate_plan(plan: dict) -> tuple[dict, Path, dict]:
    if plan.get("created") is not True:
        raise RuntimeError(f"V41 NAPOLEON did not create a story asset: {plan}")
    item = plan["item"]
    qa = item.get("qa") or {}
    if qa.get("auto_qa_passed") is not True or qa.get("story_only") is not True:
        raise RuntimeError(f"V41 NAPOLEON story QA flags are incomplete: {qa}")
    if qa.get("character_only") is not False or qa.get("person_led") is not False:
        raise RuntimeError("Person-led or character-profile content is prohibited in the BTC story stream")
    if qa.get("source_only_visuals") is not True or qa.get("ai_generated_visuals") is not False:
        raise RuntimeError("The BTC story stream requires source-only non-AI visuals")
    if qa.get("custom_miniature") is not False:
        raise RuntimeError("Custom miniatures are prohibited for BTC TikTok/Facebook stories")
    if qa.get("cover_path") or qa.get("miniature_sha256"):
        raise RuntimeError("A miniature artifact was unexpectedly attached to a no-miniature story")
    if set(qa.get("platforms") or []) != {"tiktok", "facebook_reels"}:
        raise RuntimeError("BTC NAPOLEON stories are limited to TikTok and Facebook Reels")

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
        raise RuntimeError(f"Story media QA failed: {width}x{height}, {duration:.3f}s")

    manifest_path = Path(qa["source_manifest"])
    manifest = load_json(manifest_path)
    if manifest.get("format") != "story" or manifest.get("person_led") is not False:
        raise RuntimeError("Source manifest is not an event-first story")
    if manifest.get("custom_miniature") is not False or manifest.get("thumbnail"):
        raise RuntimeError("Source manifest unexpectedly requests a miniature")
    if manifest.get("ai_generated_visuals") is not False or not manifest.get("fact_sources"):
        raise RuntimeError("Story fact/source provenance is incomplete")
    images = manifest.get("archival_images") or []
    if len(images) < 3 or any(not row.get("source_url") for row in images):
        raise RuntimeError("Every story needs at least three archival images with exact source URLs")
    videos = manifest.get("archival_videos") or []
    if any(not isinstance(row, dict) or not row.get("source_url") for row in videos):
        raise RuntimeError("Every story video clip must include a verified source_url")
    if float(qa.get("moving_archive_seconds") or 0.0) < 0.0:
        raise RuntimeError("Story moving_archive_seconds cannot be negative")
    media_qa = {
        "duration_seconds": round(duration, 3),
        "width": width,
        "height": height,
        "fps": fps,
        "frames": frames,
    }
    return item, video, media_qa


def channel2_authorized() -> bool:
    """Owner switch + token for the SECOND TikTok channel (fails closed)."""
    return (
        os.environ.get(CHANNEL2_ENABLED_ENV, "").strip() == "1"
        and os.environ.get(CHANNEL2_APPROVAL_TOKEN_ENV, "").strip() == CHANNEL2_APPROVAL
    )


def _buffer_tiktok_channels() -> list[dict]:
    """Every TikTok channel visible to the Buffer token (across organizations)."""
    rows: list[dict] = []
    org_data = _buffer_gql("query { account { organizations { id name } } }")
    for org in ((org_data.get("account") or {}).get("organizations")) or []:
        channels = _buffer_gql(
            """
            query ChannelCheck($orgId: OrganizationId!) {
              channels(input: { organizationId: $orgId }) { id name displayName service isDisconnected }
            }
            """,
            {"orgId": org["id"]},
        ).get("channels") or []
        rows.extend(channel for channel in channels if str(channel.get("service", "")).lower() == "tiktok")
    return rows


def _normalize_handle(value: str) -> str:
    return str(value or "").strip().lstrip("@").lower()


def _verify_buffer_tiktok_channel(channel_id: str) -> str:
    """Confirm through Buffer that the id is a connected TikTok channel; return its display name."""
    for channel in _buffer_tiktok_channels():
        if str(channel.get("id")) != str(channel_id):
            continue
        if channel.get("isDisconnected"):
            raise RuntimeError(f"Configured second TikTok channel {channel_id} is not a connected TikTok channel")
        return str(channel.get("displayName") or channel.get("name") or "Behind The Curtain 2")
    raise RuntimeError(f"Configured second TikTok channel {channel_id} was not found in Buffer")


def _buffer_tiktok_channel_id_by_name(handle: str) -> tuple[str, str]:
    """Resolve the second channel from its @handle (or display name) instead of the Buffer id."""
    wanted = _normalize_handle(handle)
    if not wanted:
        raise RuntimeError("Second TikTok channel handle is empty")
    matches = [
        channel for channel in _buffer_tiktok_channels()
        if not channel.get("isDisconnected")
        and wanted in {_normalize_handle(channel.get("name")), _normalize_handle(channel.get("displayName"))}
    ]
    if not matches:
        raise RuntimeError(f"No connected TikTok channel named @{wanted} was found in Buffer")
    if len({str(channel.get("id")) for channel in matches}) != 1:
        raise RuntimeError(f"Several TikTok channels are named @{wanted}; use the Buffer channel id instead")
    channel = matches[0]
    return str(channel["id"]), str(channel.get("displayName") or channel.get("name") or wanted)


def resolve_tiktok_channel(which: str = "primary") -> tuple[str, str]:
    """Return (channel_id, display_name) for the primary or the second TikTok channel."""
    which = str(which or "primary").strip().lower()
    if which == "primary":
        channel_id, channel_name = find_btc_tiktok_channel()
        if not channel_id:
            raise RuntimeError("Behind The Curtain TikTok channel is unavailable")
        return channel_id, channel_name
    if which != "secondary":
        raise RuntimeError(f"Unknown TikTok channel selector: {which}")
    if not channel2_authorized():
        raise RuntimeError("Second TikTok channel publication approval is missing or invalid")
    channel_id = os.environ.get(CHANNEL2_ID_ENV, "").strip()
    handle = os.environ.get(CHANNEL2_NAME_ENV, "").strip()
    if not channel_id and not handle:
        raise RuntimeError(
            f"Neither {CHANNEL2_ID_ENV} nor {CHANNEL2_NAME_ENV} is configured; the second TikTok channel stays blocked"
        )
    if channel_id in EXCLUDED_TIKTOK_IDS:
        raise RuntimeError("Second TikTok channel id is on the permanent exclusion list")
    primary_id, primary_name = find_btc_tiktok_channel()
    if channel_id:
        if primary_id and str(primary_id) == str(channel_id):
            raise RuntimeError("Second TikTok channel must be a different channel than the primary one")
        return channel_id, _verify_buffer_tiktok_channel(channel_id)
    resolved_id, resolved_name = _buffer_tiktok_channel_id_by_name(handle)
    if primary_id and str(primary_id) == str(resolved_id):
        raise RuntimeError(
            f"@{_normalize_handle(handle)} is the PRIMARY Behind The Curtain TikTok channel ({primary_name}); "
            "connect a different TikTok account in Buffer and use its handle"
        )
    return resolved_id, resolved_name


def preflight_story(plan_path: Path, history_path: Path,
                    tiktok_channel: str = "primary", facebook_youtube_only: bool = False) -> dict:
    """Run all local pre-upload checks before a durable claim is pushed to origin."""
    secondary = str(tiktok_channel or "primary").strip().lower() == "secondary"
    if facebook_youtube_only and secondary:
        raise RuntimeError("Facebook/YouTube-only cannot be combined with the secondary TikTok channel")
    if facebook_youtube_only and not youtube_shorts_authorized():
        raise RuntimeError("YouTube Shorts approval is required for Facebook/YouTube-only publication")
    item, video, media_qa = validate_plan(load_json(plan_path))
    production_local_date = os.environ.get("NAPOLEON_VVS_LOCAL_DATE", "").strip()
    if production_local_date and (item.get("qa") or {}).get("production_system") != PRODUCTION_SYSTEM:
        raise RuntimeError("The permanent social workflow accepts only NAPOLEON VVS production plans")
    history = load_json(history_path) if history_path.exists() else []
    event_id = str((item.get("history_entry") or {}).get("id") or "")
    if not event_id:
        raise RuntimeError("Story event id is missing")
    if any(str(row.get("id") or "") == event_id for row in history):
        raise RuntimeError(f"Repeated BTC story blocked before publication: {event_id}")
    refused, reason = pulse_too_soon(history, min_hours=min_publish_interval_hours())
    if refused:
        raise RuntimeError(f"Story refused by the minimum publish interval: {reason}")
    measured = (
        {
            "width": media_qa.get("width"),
            "height": media_qa.get("height"),
            "duration": media_qa.get("duration_seconds"),
            "fps": media_qa.get("fps"),
            "frames": media_qa.get("frames"),
            "audio": True,
        }
        if media_qa.get("width") and media_qa.get("height") and media_qa.get("duration_seconds")
        else None
    )
    spec_targets = ([] if facebook_youtube_only else ["tiktok"]) + (
        [] if secondary else ["facebook_reels"]
    ) + (["youtube_shorts"] if (youtube_shorts_authorized() and not secondary) else [])
    specs = check_platform_specs(video, spec_targets, probe=measured)
    print(f"[NAPOLEON VVS PREFLIGHT OK] event_id={event_id} platforms={sorted(specs)}", flush=True)
    return {"ok": True, "event_id": event_id, "media_qa": media_qa, "platform_specs": specs}


def publish_story(plan_path: Path, confirm: str, publish_now: bool, history_path: Path, receipt_path: Path,
                  tiktok_channel: str = "primary", facebook_youtube_only: bool = False) -> int:
    assert_authorized(confirm)
    if not publish_now:
        raise RuntimeError("Unified TikTok/Facebook story publication must use the immediate social slot")
    secondary = str(tiktok_channel or "primary").strip().lower() == "secondary"
    if facebook_youtube_only and secondary:
        raise RuntimeError("Facebook/YouTube-only cannot be combined with the secondary TikTok channel")
    if facebook_youtube_only and not youtube_shorts_authorized():
        raise RuntimeError("YouTube Shorts approval is required for Facebook/YouTube-only publication")
    item, video, media_qa = validate_plan(load_json(plan_path))
    item_qa = dict(media_qa)
    production_local_date = os.environ.get("NAPOLEON_VVS_LOCAL_DATE", "").strip()
    if production_local_date and (item.get("qa") or {}).get("production_system") != PRODUCTION_SYSTEM:
        raise RuntimeError("The permanent social workflow accepts only NAPOLEON VVS production plans")
    history = load_json(history_path) if history_path.exists() else []
    event_id = str((item.get("history_entry") or {}).get("id") or "")
    if not event_id:
        raise RuntimeError("Story event id is missing")
    if any(str(row.get("id") or "") == event_id for row in history):
        raise RuntimeError(f"Repeated BTC story blocked before publication: {event_id}")
    refused, reason = pulse_too_soon(history, min_hours=min_publish_interval_hours())
    if refused:
        raise RuntimeError(f"Story refused by the minimum publish interval: {reason}")
    # Owner: the book card and Amazon promotion are YouTube-only; TikTok/Facebook stay untouched.
    book_endcard: dict = {"status": "disabled"}
    video_tiktok = video_facebook = video
    video_youtube = video
    youtube_media_qa = dict(media_qa or {})
    if book_endcard_authorized() and youtube_shorts_authorized() and not secondary:
        video_youtube, youtube_media_qa, book_endcard = with_youtube_book_endcard(video, media_qa, video.parent)
        book_endcard.setdefault("status", "appended")
        print(f"[YOUTUBE BOOK END CARD] {book_endcard['status']} seconds="
              f"{(book_endcard.get('youtube') or {}).get('seconds')} youtube={video_youtube.name} "
              f"tiktok={video_tiktok.name} facebook={video_facebook.name}", flush=True)
    description_body = str(item["caption"])

    channel_id, channel_name = (None, None) if facebook_youtube_only else resolve_tiktok_channel("secondary" if secondary else "primary")
    platforms = ["facebook_reels"] if facebook_youtube_only else (["tiktok"] if secondary else ["tiktok", "facebook_reels"])
    # Validate the actual TikTok story and the separate Facebook/YouTube copy before publishing.
    spec_platforms = ([] if secondary else ["facebook_reels"]) + (["youtube_shorts"] if (youtube_shorts_authorized() and not secondary) else [])
    tiktok_measured = {"width": item_qa.get("width"), "height": item_qa.get("height"),
                       "duration": item_qa.get("duration_seconds"), "fps": item_qa.get("fps"),
                       "frames": item_qa.get("frames"), "audio": True} if item_qa.get("width") and item_qa.get("height") and item_qa.get("duration_seconds") else None
    measured = ({"width": media_qa.get("width"), "height": media_qa.get("height"), "duration": media_qa.get("duration_seconds"),
                 "fps": media_qa.get("fps"), "frames": media_qa.get("frames"), "audio": True}
                if media_qa.get("width") and media_qa.get("height") and media_qa.get("duration_seconds") else None)
    platform_specs = {} if facebook_youtube_only else check_platform_specs(video_tiktok, ["tiktok"], probe=tiktok_measured)
    if not secondary:
        if "facebook_reels" in spec_platforms:
            platform_specs.update(check_platform_specs(video_facebook, ["facebook_reels"], probe=measured))
        if "youtube_shorts" in spec_platforms:
            youtube_measured = ({"width": youtube_media_qa.get("width"), "height": youtube_media_qa.get("height"),
                                "duration": youtube_media_qa.get("duration_seconds"), "fps": youtube_media_qa.get("fps"),
                                "frames": youtube_media_qa.get("frames"), "audio": True}
                               if youtube_media_qa.get("width") and youtube_media_qa.get("height") and youtube_media_qa.get("duration_seconds") else None)
            platform_specs.update(check_platform_specs(video_youtube, ["youtube_shorts"], probe=youtube_measured))

    # TikTok-only one-frame clean cover (frame 0 at 0.00 s = 1/30 s, thumbnailOffset = 0 ms).
    # The story itself stays miniature-free; the book ending is for Facebook/YouTube only.
    oneframe_enabled = oneframe_cover_authorized()
    oneframe_error = None
    used_photos, used_covers = used_cover_hashes(history)
    try:
        tiktok_video, thumbnail_offset_ms, oneframe_report = build_tiktok_asset(
            item, video_tiktok, oneframe_enabled, used_photos, used_covers,
            cover_seed=event_id, avoid_ideas=recent_cover_ideas(history), ai_images=cover_ai_authorized())
    except Exception as exc:
        # Never lose the story slot over the cover: fall back to the master story without
        # thumbnail metadata, say it loudly, and keep the trace in history + receipt.
        print(f"::error title=ONE-FRAME COVER NOT APPLIED::{str(exc)[:300]}", flush=True)
        print(f"[NAPOLEON TIKTOK COVER] FAILED -> publishing the master story without cover: {exc}", flush=True)
        oneframe_error = str(exc)[:500]
        tiktok_video, thumbnail_offset_ms, oneframe_report = video, None, None
        oneframe_enabled = False
    row_oneframe_requested = oneframe_cover_authorized()
    print(
        f"[NAPOLEON TIKTOK COVER] oneframe={oneframe_enabled} asset={tiktok_video.name} "
        f"thumbnail_offset_ms={thumbnail_offset_ms}", flush=True,
    )
    accepted, verified, final_status = {"post_id": None}, {}, "skipped_by_owner"
    if not facebook_youtube_only:
        print(f"[NAPOLEON TIKTOK ROUTE] channel={tiktok_channel} id={channel_id} name={channel_name} platforms={platforms}", flush=True)
        accepted = publish_to_buffer(
            channel_id,
            str(tiktok_video),
            str(item["caption"]),
            delay_minutes=0,
            publish_now=True,
            thumbnail_offset_ms=thumbnail_offset_ms,
        )
        verified = _wait_buffer_sent(channel_id, accepted["post_id"], timeout_seconds=480)
        final_status = str(verified.get("status") or accepted.get("status") or "").lower()
        if final_status != "sent":
            raise RuntimeError(f"TikTok story did not reach sent state: {verified}")

    now = dt.datetime.now(UTC)
    row = {
        **item["history_entry"],
        "production_system": PRODUCTION_SYSTEM,
        "production_local_date": production_local_date or now.astimezone(dt.timezone(dt.timedelta(hours=1))).date().isoformat(),
        "platforms": platforms,
        "book_endcard": endcard_summary(book_endcard if book_endcard_authorized() and youtube_shorts_authorized() and not secondary else None),
        "tiktok_channel": None if facebook_youtube_only else ("secondary" if secondary else "primary"),
        "tiktok_channel_id": channel_id,
        "buffer_post_id": accepted["post_id"],
        "tiktok_status": final_status,
        "tiktok_external_link": verified.get("externalLink"),
        "social_slot": os.environ.get("SOCIAL_SLOT", "").strip(),
        "publication_kind": os.environ.get("PULSE_KIND", "regular").strip() or "regular",
        "publication_key": os.environ.get("PULSE_PUBLICATION_KEY", "").strip(),
        "accepted_at_utc": now.isoformat(),
        "tiktok_oneframe_cover": oneframe_enabled and not facebook_youtube_only,
        "tiktok_oneframe_cover_error": oneframe_error,
        "thumbnail_offset_ms": None if facebook_youtube_only else thumbnail_offset_ms,
    }
    if oneframe_report:
        cover_report = oneframe_report.get("cover") or {}
        verification = oneframe_report.get("verification") or {}
        row["tiktok_cover_name"] = cover_report.get("name")
        row["tiktok_cover_sha256"] = cover_report.get("cover_sha256")
        row["tiktok_cover_photo_sha256"] = oneframe_report.get("photo_sha256")
        row["tiktok_cover_image_source"] = "ai" if oneframe_report.get("photo_mode") == "ai" else "archival"
        row["tiktok_cover_ai_engine"] = oneframe_report.get("ai_engine")
        row["tiktok_cover_idea"] = cover_report.get("idea")          # the generated composition (continuous values)
        row["tiktok_cover_unique"] = bool(cover_report.get("cover_sha256")) and cover_report.get("cover_sha256") not in used_covers
        row["tiktok_asset_sha256"] = verification.get("tiktok_asset_sha256")
        row["tiktok_oneframe_verified"] = bool(verification.get("verified"))
    # Do not record a publication before an external post has actually succeeded.
    history_path.parent.mkdir(parents=True, exist_ok=True)
    if not facebook_youtube_only:
        history.append(row)
        history_path.write_text(json.dumps(history[-5000:], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    facebook_reel_id = None
    if secondary:
        # The second channel is TikTok-only by owner policy: no Facebook surface.
        row["facebook_status"] = "skipped_second_tiktok_channel"
        row["crossposted_same_asset"] = False
    else:
        if not fb_is_configured():
            raise RuntimeError("BTC Facebook credentials are missing")
        # No thumb_path: Facebook chooses from the story and optional end-clip frames.
        facebook_reel_id = upload_fb_reel(video_facebook, item["title"], description_body, thumb_path=None)
        if not facebook_reel_id:
            raise RuntimeError("BTC Facebook Reel returned no id")
        row["facebook_reel_id"] = str(facebook_reel_id)
        row["facebook_status"] = "published"
        # Same story on both platforms; with the one-frame cover the TikTok copy differs on frame 0 only.
        row["crossposted_same_asset"] = False if facebook_youtube_only else not oneframe_enabled
        if facebook_youtube_only:
            row["accepted_at_utc"] = dt.datetime.now(UTC).isoformat()
            history.append(row)
    history_path.write_text(json.dumps(history[-5000:], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # YouTube Shorts: same master, official packaging, its own official 1080x1920 miniature — never at the
    # expense of the already-live TikTok/Facebook story.
    youtube: dict | None = None
    youtube_cover = (oneframe_report or {}).get("cover") or {}
    youtube_quota_reason = youtube_short_skip_reason(
        history, now, os.environ.get("PULSE_KIND", "random"), youtube_daily_cap())
    if secondary or not youtube_shorts_authorized():
        row["youtube_status"] = "disabled"
    elif book_endcard_authorized() and book_endcard.get("status") != "appended":
        row["youtube_status"] = "skipped_book_endcard_failed"
        row["youtube_skip_reason"] = "required YouTube-only book end card did not pass render/verification; no plain-story fallback uploaded"
    elif youtube_quota_reason:
        row["youtube_status"] = ("skipped_peak_quota_reserve"
                                  if youtube_quota_reason.startswith("YouTube quota slot reserved")
                                  else "skipped_daily_quota_cap")
        row["youtube_skip_reason"] = youtube_quota_reason
    elif not oneframe_enabled or not youtube_cover.get("idea") or not oneframe_report.get("photo_path"):
        row["youtube_status"] = "skipped_no_generated_cover"
        row["youtube_skip_reason"] = "the official 1080x1920 thumbnail is derived from the generated cover idea; none was rendered"
    else:
        try:
            thumbnail = render_youtube_thumbnail(oneframe_report, str(youtube_cover.get("name") or ""),
                                                 video.parent / "tiktok_oneframe" / YOUTUBE_THUMBNAIL_NAME)
            youtube = publish_youtube_short(item, video_youtube, thumbnail)
            row.update(youtube)
            row["youtube_status"] = "published"
            platforms.append("youtube_shorts")
            row["platforms"] = list(platforms)
        except Exception as exc:  # YouTube never jeopardises the already-live TikTok/Facebook story
            text = str(exc)
            quota = "quotaExceeded" in text or ("quota" in text.lower() and "exceed" in text.lower())
            row["youtube_status"] = "skipped_quota_exceeded" if quota else "failed"
            row["youtube_error"] = text[:500]
            print(f"::error title=YOUTUBE SHORT NOT PUBLISHED::{text[:300]}", flush=True)
    history_path.write_text(json.dumps(history[-5000:], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    cover_report = (oneframe_report or {}).get("cover") or {}
    verification = (oneframe_report or {}).get("verification") or {}
    receipt = {
        "system": ("NAPOLEON VVS — second TikTok channel: a different story every 4 hours at a random minute"
                   if secondary else "NAPOLEON VVS — endless pulse: one story every 4–5 h as Shorts on TikTok + Facebook Reels + YouTube"),
        "production_system": PRODUCTION_SYSTEM,
        "production_local_date": row["production_local_date"],
        "content_id": item["content_id"],
        "event_id": event_id,
        "story_topic": (item.get("qa") or {}).get("story_topic"),
        "title": item["title"],
        "platforms": platforms,
        "tiktok_channel": row["tiktok_channel"],
        "tiktok_channel_id": channel_id,
        "character_profile": False,
        "custom_miniature": False,
        "tiktok_oneframe_cover": oneframe_enabled and not facebook_youtube_only,
        "tiktok_oneframe_cover_requested": row_oneframe_requested and not facebook_youtube_only,
        "tiktok_oneframe_cover_error": oneframe_error,
        "tiktok_cover": ({
            "style": "Sunny Day clean cover: real image + thin frame + big name only",
            "cover_frames": oneframe_report.get("cover_frames"),
            "cover_seconds": oneframe_report.get("cover_seconds"),
            "cover_frame_index": oneframe_report.get("cover_frame_index"),
            "name": cover_report.get("name"),
            "name_lines": cover_report.get("name_lines"),
            "idea": cover_report.get("idea"),
            "ornament": cover_report.get("ornament"),
            "photo_mode": oneframe_report.get("photo_mode"),
            "photo_source_url": oneframe_report.get("photo_source_url"),
            "cover_sha256": cover_report.get("cover_sha256"),
            "verified": verification.get("verified"),
            "audio_identical_to_master": verification.get("audio_identical"),
            "frame0_vs_cover_mad": verification.get("frame0_vs_cover_mad"),
            "tiktok_asset_sha256": verification.get("tiktok_asset_sha256"),
        } if oneframe_enabled and not facebook_youtube_only else None),
        "thumbnail_offset_ms": None if facebook_youtube_only else thumbnail_offset_ms,
        "master_asset_sha256": sha256_file(video),
        "source_only_visuals": True,
        "ai_generated_visuals": False,
        "exact_archival_video_count": int((item.get("qa") or {}).get("exact_archival_video_count") or 0),
        "moving_archive_seconds": float((item.get("qa") or {}).get("moving_archive_seconds") or 0),
        "channel": channel_name,
        "tiktok_status": final_status,
        "buffer_post_id": accepted["post_id"],
        "tiktok_external_link": verified.get("externalLink"),
        "facebook_reel_id": str(facebook_reel_id) if facebook_reel_id else None,
        "facebook_status": row["facebook_status"],
        "youtube_status": row["youtube_status"],
        "youtube_short": ({**youtube, "miniature": "official 1080x1920 JPEG rendered from the same cover idea"} if youtube else None),
        "youtube_error": row.get("youtube_error"),
        "youtube_skip_reason": row.get("youtube_skip_reason"),
        "platform_specs": platform_specs,
        "book_endcard": book_endcard,
        "book_url": book_footer().strip() if book_endcard_authorized() else None,
        "cover_image_source": row.get("tiktok_cover_image_source"),
        "cover_ai_engine": row.get("tiktok_cover_ai_engine"),
        "crossposted_same_asset": row["crossposted_same_asset"],
        "social_slot": os.environ.get("SOCIAL_SLOT", "").strip(),
        "publication_kind": os.environ.get("PULSE_KIND", "regular").strip() or "regular",
        "publication_key": os.environ.get("PULSE_PUBLICATION_KEY", "").strip(),
        **media_qa,
        "verified_at_utc": dt.datetime.now(UTC).isoformat(),
    }
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    receipt_path.write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(
        f"[NAPOLEON VVS LIVE] channel={row['tiktok_channel']} TikTok={accepted['post_id']} "
        f"Facebook={facebook_reel_id or 'skipped'} YouTube={(youtube or {}).get('youtube_video_id') or row['youtube_status']} "
        f"topic={receipt['story_topic']}",
        flush=True,
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", required=True)
    parser.add_argument("--confirm", default="")
    parser.add_argument("--publish-now", action="store_true")
    parser.add_argument("--validate-only", action="store_true",
                        help="Run all local plan/manifest/cadence/spec checks before claiming a slot")
    parser.add_argument("--history", default="state/v41_napoleon_story_history.json")
    parser.add_argument("--receipt", default="state/v41_napoleon_story_receipt.json")
    parser.add_argument("--facebook-youtube-only", action="store_true", help="Publish only Facebook and YouTube, never TikTok")
    parser.add_argument("--tiktok-channel", default="primary", choices=["primary", "secondary"],
                        help="secondary = second TikTok channel only (no Facebook), owner-approved")
    args = parser.parse_args()
    if args.validate_only:
        preflight_story(
            Path(args.plan),
            Path(args.history),
            tiktok_channel=args.tiktok_channel,
            facebook_youtube_only=args.facebook_youtube_only,
        )
        return 0
    if not args.confirm:
        parser.error("the following arguments are required: --confirm")
    return publish_story(
        Path(args.plan), args.confirm, args.publish_now,
        Path(args.history), Path(args.receipt), tiktok_channel=args.tiktok_channel, facebook_youtube_only=args.facebook_youtube_only,
    )


if __name__ == "__main__":
    raise SystemExit(main())

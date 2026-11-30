"""
uploader_v15.py — Zero-Touch YouTube Data API v3 Uploader + Thumbnail Setter + Telegram Alert
Also supports checking Google Drive '01 — READY TO PUBLISH' queue for flagship Behind The Curtain episodes!
"""
import os
import json
import urllib.request
import urllib.parse

from v100_living_archive import assert_upload_allowed
from supernova_core import assert_publish_unlocked


def send_telegram(text):
    tok = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    cid = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not tok or not cid:
        return
    try:
        url = f"https://api.telegram.org/bot{tok}/sendMessage"
        data = urllib.parse.urlencode({"chat_id": cid, "text": text, "parse_mode": "HTML"}).encode("utf-8")
        urllib.request.urlopen(urllib.request.Request(url, data=data, method="POST"), timeout=15)
    except Exception as e:
        print(f"[TELEGRAM WARN] {e}")


def get_google_creds(scopes):
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    refresh_token = (os.environ.get("YOUTUBE_REFRESH_TOKEN") or os.environ.get("GOOGLE_REFRESH_TOKEN") or "").strip()
    client_id = (os.environ.get("YOUTUBE_CLIENT_ID") or os.environ.get("GOOGLE_CLIENT_ID") or "").strip()
    client_secret = (os.environ.get("YOUTUBE_CLIENT_SECRET") or os.environ.get("GOOGLE_CLIENT_SECRET") or "").strip()
    if not (refresh_token and client_id and client_secret):
        raise RuntimeError("Missing YouTube OAuth secrets! Set YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET, YOUTUBE_REFRESH_TOKEN.")
    creds = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=client_id,
        client_secret=client_secret,
        scopes=scopes,
    )
    creds.refresh(Request())
    return creds


def get_youtube_service():
    from googleapiclient.discovery import build
    creds = get_google_creds([
        "https://www.googleapis.com/auth/youtube.upload",
        "https://www.googleapis.com/auth/youtube.force-ssl",
    ])
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


# ==============================================================================
# WARNOCTIS-STYLE ROTATING US/EU PRIME TIME SCHEDULER (Native YouTube publishAt)
# Varies go-live hour across US/EU Prime Windows (14:45-23:45 UTC) every day,
# staggered per channel with organic random minutes — zero robotic pattern!
# ==============================================================================
_US_PRIME_WINDOWS_UTC = {
    # (start_hour, start_min, span_minutes) per weekday (0=Mon .. 6=Sun)
    "behind_the_curtain": [
        (18, 30, 75),  # Mon: 18:30-19:45 UTC (1:30-2:45 PM ET)
        (15, 0,  75),  # Tue: 15:00-16:15 UTC (10:00-11:15 AM ET)
        (21, 30, 75),  # Wed: 21:30-22:45 UTC (4:30-5:45 PM ET)
        (16, 45, 75),  # Thu: 16:45-18:00 UTC (11:45 AM-1:00 PM ET)
        (20, 0,  75),  # Fri: 20:00-21:15 UTC (3:00-4:15 PM ET)
        (14, 45, 75),  # Sat: 14:45-16:00 UTC (9:45-11:00 AM ET)
        (22, 15, 75),  # Sun: 22:15-23:30 UTC (5:15-6:30 PM ET)
    ],
    "history_unsealed": [
        (21, 45, 75),  # Mon: 21:45-23:00 UTC (4:45-6:00 PM ET)
        (18, 15, 75),  # Tue: 18:15-19:30 UTC (1:15-2:30 PM ET)
        (15, 15, 75),  # Wed: 15:15-16:30 UTC (10:15-11:30 AM ET)
        (20, 30, 75),  # Thu: 20:30-21:45 UTC (3:30-4:45 PM ET)
        (16, 15, 75),  # Fri: 16:15-17:30 UTC (11:15 AM-12:30 PM ET)
        (22, 0,  75),  # Sat: 22:00-23:15 UTC (5:00-6:15 PM ET)
        (17, 0,  75),  # Sun: 17:00-18:15 UTC (12:00-1:15 PM ET)
    ],
    "last_map_standing": [
        (15, 30, 75),  # Mon: 15:30-16:45 UTC (10:30-11:45 AM ET)
        (21, 15, 75),  # Tue: 21:15-22:30 UTC (4:15-5:30 PM ET)
        (18, 0,  75),  # Wed: 18:00-19:15 UTC (1:00-2:15 PM ET)
        (22, 20, 75),  # Thu: 22:20-23:35 UTC (5:20-6:35 PM ET)
        (18, 15, 75),  # Fri: 18:15-19:30 UTC (1:15-2:30 PM ET)
        (18, 30, 75),  # Sat: 18:30-19:45 UTC (1:30-2:45 PM ET)
        (19, 45, 75),  # Sun: 19:45-21:00 UTC (2:45-4:00 PM ET)
    ],
}


def pick_us_prime_publish_at(channel_key: str, now_utc=None):
    """Return the next future rotating US/EU Prime slot.

    Scheduled workflows NEVER fall back to an immediate public release when rendering finishes late;
    they roll safely into the following day's prime window. Manual workflow_dispatch keeps its
    intentional immediate fallback, subject to the final V100 not-before upload guard.
    """
    import random
    from datetime import datetime, timedelta, timezone

    if os.environ.get("GITHUB_EVENT_NAME", "").strip() == "workflow_dispatch":
        return None
    if os.environ.get("DISABLE_PRIME_SCHEDULE", "").strip().lower() in ("1", "true", "yes"):
        return None

    now = now_utc or datetime.now(timezone.utc)
    windows = _US_PRIME_WINDOWS_UTC.get(channel_key, _US_PRIME_WINDOWS_UTC["behind_the_curtain"])
    for day_offset in (0, 1):
        day = now + timedelta(days=day_offset)
        h, m, span = windows[day.weekday()]
        base_dt = day.replace(hour=h, minute=m, second=0, microsecond=0)
        target_dt = base_dt + timedelta(minutes=random.randint(2, max(10, span)))
        day_cap = day.replace(hour=23, minute=49, second=0, microsecond=0)
        if target_dt > day_cap:
            target_dt = day_cap - timedelta(minutes=random.randint(3, 18))
        if target_dt > now + timedelta(minutes=18):
            return target_dt.strftime("%Y-%m-%dT%H:%M:00Z")
    return (now + timedelta(days=1, hours=1)).strftime("%Y-%m-%dT%H:%M:00Z")


def upload_video_to_youtube(mp4_path, title, description, tags, privacy="public", thumbnail_path=None, publish_at=None):
    # Two independent fail-closed gates: historical date floor + explicit owner SUPERNOVA unlock.
    assert_upload_allowed()
    assert_publish_unlocked("YouTube video upload")
    from googleapiclient.http import MediaFileUpload
    yt = get_youtube_service()
    body = {
        "snippet": {
            "title": title[:98],
            "description": description[:4900],
            "tags": tags[:20],
            "categoryId": "27",
            "defaultLanguage": "en",
            "defaultAudioLanguage": "en",
        },
        "status": (
            {
                "privacyStatus": "private",
                "publishAt": publish_at,
                "selfDeclaredMadeForKids": False,
            }
            if (publish_at and privacy == "public")
            else {
                "privacyStatus": privacy,
                "selfDeclaredMadeForKids": False,
            }
        ),
    }
    media = MediaFileUpload(mp4_path, mimetype="video/mp4", chunksize=8 * 1024 * 1024, resumable=True)
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    resp = None
    while resp is None:
        status, resp = req.next_chunk()
        if status:
            print(f"  [YT UPLOAD] {int(status.progress() * 100)}%", flush=True)
    vid_id = resp["id"]
    _pub_lbl = f"SCHEDULED US PRIME publishAt={publish_at}" if (publish_at and privacy == "public") else f"privacy={privacy}"
    print(f"[YOUTUBE LIVE!] https://www.youtube.com/watch?v={vid_id} ({_pub_lbl})")

    thumbnail_set = False
    if thumbnail_path and os.path.exists(thumbnail_path):
        is_sh = ("#shorts" in (title or "").lower()) or ("#shorts" in (description or "").lower()) or ("short" in str(mp4_path).lower())
        thumbnail_set = _set_thumbnail_with_shorts_guarantee(yt, vid_id, thumbnail_path, is_short=is_sh)
    if os.environ.get("REQUIRE_YOUTUBE_MINIATURE", "0").strip().lower() in {"1", "true", "yes", "on"} and not thumbnail_set:
        raise RuntimeError(f"[MINIATURE REQUIRED] YouTube did not accept the unique cover for {vid_id}")

    try:
        from yt_multilang_seo import apply_multilang_localizations
        apply_multilang_localizations(yt, vid_id, title=title, description=description)
    except Exception as _ml_exc:
        print(f'[YT MULTILANG] skipped safely: {_ml_exc}', flush=True)

    return vid_id


def _set_thumbnail_with_shorts_guarantee(yt, vid_id: str, thumbnail_path: str, is_short: bool = False) -> bool:
    """
    Waits until YouTube finishes video processing (`processingStatus == 'succeeded'`)
    BEFORE calling `thumbnails().set`, and for Shorts explicitly verifies that YouTube
    generated `shortsAspectRatio` (`sardefault.jpg`, the exact image shown on `/shorts`!).
    Retries automatically if YouTube's Shorts pipeline hasn't registered `sardefault.jpg` yet.
    """
    import time as _t
    from googleapiclient.http import MediaFileUpload as _MFU

    # 1) Wait for processingStatus == 'succeeded' (prevents YouTube dropping shortsAspectRatio!)
    print(f"  [YT THUMB] Waiting for YouTube processing on {vid_id}...", flush=True)
    for poll in range(22):  # up to ~176s
        try:
            info = yt.videos().list(part="processingDetails,contentDetails", id=vid_id).execute()
            items = info.get("items", [])
            if items:
                pstat = items[0].get("processingDetails", {}).get("processingStatus", "")
                if pstat == "succeeded":
                    print(f"  [YT THUMB] Processing succeeded on poll #{poll+1} — settling 8s for Shorts pipeline...", flush=True)
                    _t.sleep(8)
                    break
                if pstat in ("failed", "terminated"):
                    print(f"  [YT THUMB] Processing status={pstat}", flush=True)
                    break
        except Exception as pe:
            print(f"  [YT THUMB] Poll warning: {pe}", flush=True)
            if "quotaExceeded" in str(pe):
                break
        _t.sleep(8)

    # 2) Upload thumbnail & verify `shortsAspectRatio` (sardefault.jpg) for Shorts!
    ok = False
    max_attempts = 4 if is_short else 2
    for attempt in range(1, max_attempts + 1):
        try:
            yt.thumbnails().set(
                videoId=vid_id,
                media_body=_MFU(str(thumbnail_path), mimetype="image/jpeg"),
            ).execute()
            ok = True
            if not is_short:
                print(f"  [YT THUMB OK!] Set custom 16:9 thumbnail on {vid_id}", flush=True)
                return True
            _t.sleep(5)
            chk = yt.videos().list(part="snippet", id=vid_id).execute()
            thumbs = (chk.get("items") or [{}])[0].get("snippet", {}).get("thumbnails", {})
            if "shortsAspectRatio" in thumbs:
                print(f"  [YT SHORTS MINIATURE VERIFIED OK!] shortsAspectRatio (sardefault.jpg) LIVE on {vid_id} (attempt {attempt})", flush=True)
                return True
            print(f"  [YT SHORTS MINIATURE] attempt {attempt}/{max_attempts}: sardefault.jpg not ready yet — retrying in 20s...", flush=True)
            _t.sleep(20)
        except Exception as e:
            print(f"  [YT THUMB] Attempt {attempt} warning: {e}", flush=True)
            _t.sleep(10)
    if not ok and not is_short and thumbnail_path and os.path.exists(str(thumbnail_path)):
        try:
            import shutil as _sh_t
            os.makedirs('thumbs_v40', exist_ok=True)
            _dst = os.path.join('thumbs_v40', f'{vid_id}.jpg')
            _sh_t.copy2(str(thumbnail_path), _dst)
            print(f'  [YT THUMB QUEUED FOR AUTO-SYNC] Saved IDEA-1 thumbnail to {_dst} for next quota reset!', flush=True)
        except Exception as _qe:
            print(f'  [YT THUMB QUEUE WARN] {_qe}', flush=True)
    return ok

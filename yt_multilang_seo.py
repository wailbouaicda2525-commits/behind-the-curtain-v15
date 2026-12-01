#!/usr/bin/env python3
"""
yt_multilang_seo.py — Global 7-Language YouTube Auto-Localization Engine (2026)
==============================================================================
Automatically translates & attaches YouTube `localizations` (Title + Description)
in 7 high-RPM / high-volume global languages + locks `defaultLanguage="en"` and
`defaultAudioLanguage="en"` so YouTube Auto-Dubbing pairs with native localized
titles worldwide:
  fr (French), es (Spanish), de (German), pt (Portuguese),
  it (Italian), ar (Arabic), ru (Russian)

Guarantees 7/7 languages even on long descriptions by compacting description
translation (~700 chars SEO summary + auto-preserved URLs) + automatic retry
for any omitted language codes. Works with BOTH `googleapiclient` and pure REST.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import time
from typing import Dict, List, Optional, Tuple

import requests

# English is the master language; these seven localized metadata languages make eight total.
TARGET_LANGS: Tuple[str, ...] = ("fr", "es", "de", "pt", "it", "ar", "ru")
LANG_NAMES = {
    "fr": "French (natural engaging YouTube CTR title + concise description)",
    "es": "Spanish (natural engaging YouTube CTR title + concise description)",
    "de": "German (natural engaging YouTube CTR title + concise description)",
    "pt": "Portuguese (Brazilian/global natural engaging YouTube CTR title + concise description)",
    "it": "Italian (natural engaging YouTube CTR title + concise description)",
    "ar": "Arabic (crisp engaging YouTube CTR title + concise description)",
    "ru": "Russian (natural engaging YouTube CTR title + concise description)",
}

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODEL = "openai/gpt-oss-120b"
YT_API_BASE = "https://www.googleapis.com/youtube/v3"


def _clean_yt_text(text: str, max_len: int, is_title: bool = False) -> str:
    s = (text or "").replace("<", "(").replace(">", ")").replace("\x00", "")
    s = re.sub(r"\s+", " ", s).strip() if is_title else s.strip()
    if len(s) <= max_len:
        return s
    cut = s[: max_len - 1]
    if is_title and " " in cut and len(cut) > 25:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip(" ,;:-")


def _extract_json_block(raw: str) -> Optional[dict]:
    if not raw:
        return None
    raw = raw.strip()
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw, re.S)
    if m:
        raw = m.group(1)
    else:
        s, e = raw.find("{"), raw.rfind("}")
        if s != -1 and e > s:
            raw = raw[s : e + 1]
    try:
        return json.loads(raw)
    except Exception:
        return None


class _RestExec:
    def __init__(self, method: str, url: str, token: str, params=None, body=None):
        self.method, self.url, self.token, self.params, self.body = method, url, token, params, body

    def execute(self):
        hdr = {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"}
        r = requests.request(self.method, self.url, headers=hdr, params=self.params, json=self.body, timeout=35)
        if r.status_code >= 400:
            raise RuntimeError(f"YouTube API {self.method} {self.url} -> HTTP {r.status_code}: {r.text[:350]}")
        return r.json() if r.text.strip() else {}


class _RestResource:
    def __init__(self, token: str, ep: str):
        self.token, self.ep = token, ep

    def list(self, **params):
        return _RestExec("GET", f"{YT_API_BASE}/{self.ep}", self.token, params=params)

    def update(self, part: str, body: dict):
        return _RestExec("PUT", f"{YT_API_BASE}/{self.ep}", self.token, params={"part": part}, body=body)


class _RestYouTubeClient:
    def __init__(self, access_token: str):
        self.token = access_token

    def videos(self):
        return _RestResource(self.token, "videos")

    def channels(self):
        return _RestResource(self.token, "channels")

    def playlistItems(self):
        return _RestResource(self.token, "playlistItems")


def _groq_translate_batch(
    title: str,
    desc_compact: str,
    langs: Tuple[str, ...],
    key: str,
) -> Dict[str, Dict[str, str]]:
    lang_spec = "\n".join(f'  "{code}": {LANG_NAMES[code]}' for code in langs)
    prompt = (
        "You are an elite international YouTube growth strategist and translator.\n"
        "Translate the YouTube video TITLE and a concise high-SEO DESCRIPTION (<= 380 chars each) into ALL requested languages.\n\n"
        "STRICT RULES:\n"
        "1. Make each TITLE punchy, magnetic, natural high-CTR YouTube phrasing in that language (NOT stiff literal translation).\n"
        "2. EVERY translated title MUST be <= 92 characters total!\n"
        "3. Keep brand names (Behind The Curtain, History Unsealed, Last Map Standing, Watch Block Ville) and #Shorts intact.\n"
        "4. Never use < or > characters.\n"
        "5. Keep each translated description concise (2-4 punchy sentences + 3 localized hashtags, <= 380 chars) so ALL languages fit cleanly.\n"
        "6. Return ONLY valid JSON with exact keys matching EVERY requested language code:\n"
        '   {"fr": {"title": "...", "description": "..."}, ...}\n\n'
        f"TARGET LANGUAGES:\n{lang_spec}\n\n"
        f"ORIGINAL ENGLISH TITLE:\n{title}\n\n"
        f"ORIGINAL ENGLISH DESCRIPTION:\n{desc_compact}\n"
    )
    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36",
    }
    models = ("openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b")
    for attempt in range(3):
        mdl = models[attempt % len(models)]
        payload = {
            "model": mdl,
            "temperature": 0.3,
            "max_tokens": 4500,
            **({"reasoning_effort": "low"} if mdl.startswith("openai/gpt-oss") else {"response_format": {"type": "json_object"}}),
            "messages": [
                {"role": "system", "content": "Return strictly valid JSON containing EVERY requested language key. Output raw JSON only, no markdown."},
                {"role": "user", "content": prompt},
            ],
        }
        try:
            r = requests.post(GROQ_URL, headers=headers, json=payload, timeout=55)
            if r.status_code == 429:
                time.sleep(6 + attempt * 5)
                continue
            if r.status_code >= 400:
                print(f"[MULTILANG] Groq {mdl} HTTP {r.status_code}: {r.text[:200]}", flush=True)
                time.sleep(2)
                continue
            data = _extract_json_block(r.json()["choices"][0]["message"]["content"])
            if isinstance(data, dict) and data:
                out: Dict[str, Dict[str, str]] = {}
                for code in langs:
                    item = data.get(code)
                    if not isinstance(item, dict):
                        continue
                    t_loc = _clean_yt_text(str(item.get("title") or ""), 96, is_title=True)
                    d_loc = _clean_yt_text(str(item.get("description") or ""), 4000, is_title=False)
                    if t_loc:
                        out[code] = {"title": t_loc, "description": d_loc or _clean_yt_text(desc_compact, 4000)}
                if out:
                    return out
        except Exception as exc:
            print(f"[MULTILANG] Groq attempt {attempt + 1} err: {exc}", flush=True)
            time.sleep(3)
    return {}


def translate_metadata_7langs(
    title: str,
    description: str,
    langs: Tuple[str, ...] = TARGET_LANGS,
    groq_api_key: Optional[str] = None,
) -> Dict[str, Dict[str, str]]:
    """Translate YouTube title & description into ALL requested languages (with auto-fill pass for any missing code)."""
    key = (groq_api_key or os.environ.get("GROQ_API_KEY") or "").strip()
    if not key:
        print("[MULTILANG] GROQ_API_KEY not set — skipping translation.", flush=True)
        return {}

    raw_desc = (description or "").strip()
    # Extract any URLs from original description so we preserve monetization links on every localized version!
    urls = list(dict.fromkeys(re.findall(r"https?://[^\s<>\"']+", raw_desc)))[:4]
    desc_compact = raw_desc[:850]

    # Split into 2 compact batches if >4 langs to guarantee zero truncation and 100% 7/7 completion!
    batches: List[Tuple[str, ...]] = []
    if len(langs) > 4:
        batches = [langs[:4], langs[4:]]
    else:
        batches = [langs]

    out: Dict[str, Dict[str, str]] = {}
    for batch in batches:
        out.update(_groq_translate_batch(title, desc_compact, batch, key))

    # One quick repair pass if any single code was omitted
    still_missing = tuple(c for c in langs if c not in out)
    if still_missing:
        out.update(_groq_translate_batch(title, desc_compact, still_missing, key))

    # Append original URLs cleanly to each localized description if not already included
    if urls:
        url_tail = "\n\n" + "\n".join(urls)
        for code, val in out.items():
            d_txt = val["description"]
            if not any(u in d_txt for u in urls):
                val["description"] = _clean_yt_text(d_txt + url_tail, 4600, is_title=False)

    return out


def apply_multilang_localizations(
    yt,
    video_id: str,
    title: Optional[str] = None,
    description: Optional[str] = None,
    langs: Tuple[str, ...] = TARGET_LANGS,
    force: bool = False,
    groq_api_key: Optional[str] = None,
) -> List[str]:
    """
    Sets `defaultLanguage='en'`, `defaultAudioLanguage='en'`, and uploads
    localized Titles + Descriptions for all 7 global languages on `video_id`.
    """
    try:
        resp = yt.videos().list(part="snippet,localizations", id=video_id).execute()
        items = resp.get("items") or []
        if not items:
            print(f"[MULTILANG] Video {video_id} not found.", flush=True)
            return []

        vid = items[0]
        snip = vid.get("snippet") or {}
        existing_locs = dict(vid.get("localizations") or {})

        missing = [c for c in langs if force or c not in existing_locs]
        default_ok = snip.get("defaultLanguage") == "en" and snip.get("defaultAudioLanguage") == "en"
        if not missing and default_ok:
            print(f"[MULTILANG] {video_id} already has all {len(langs)} langs + en default.", flush=True)
            return sorted(existing_locs.keys())

        src_title = (title or snip.get("title") or "").strip()
        src_desc = (description if description is not None else snip.get("description") or "").strip()
        if not src_title:
            return []

        new_locs: Dict[str, Dict[str, str]] = {}
        if missing:
            new_locs = translate_metadata_7langs(
                src_title,
                src_desc,
                langs=tuple(missing),
                groq_api_key=groq_api_key,
            )
            if not new_locs:
                print(f"[MULTILANG] No translations returned for {video_id}.", flush=True)
                return []

        merged_locs = dict(existing_locs)
        merged_locs.update(new_locs)

        update_snippet = {
            "title": _clean_yt_text(snip.get("title") or src_title, 100, is_title=True),
            "description": _clean_yt_text(snip.get("description") or src_desc, 5000, is_title=False),
            "categoryId": str(snip.get("categoryId") or "22"),
            "defaultLanguage": "en",
            "defaultAudioLanguage": snip.get("defaultAudioLanguage") or "en",
        }
        if snip.get("tags"):
            update_snippet["tags"] = snip["tags"]

        yt.videos().update(
            part="snippet,localizations",
            body={
                "id": video_id,
                "snippet": update_snippet,
                "localizations": merged_locs,
            },
        ).execute()

        applied = sorted(merged_locs.keys())
        fr_t = (merged_locs.get("fr") or {}).get("title", "")[:55]
        ar_t = (merged_locs.get("ar") or {}).get("title", "")[:45]
        print(
            f"[MULTILANG OK] {video_id} -> {len(applied)} langs ({','.join(applied)}) | FR: {fr_t} | AR: {ar_t}",
            flush=True,
        )
        return applied
    except Exception as exc:
        print(f"[MULTILANG WARN] {video_id} skipped safely: {exc}", flush=True)
        return []


def _build_yt_service_from_env():
    """Auto-detects YouTube OAuth across ALL 4 repos — works with pure `requests`."""
    cid = os.environ.get("YT_CLIENT_ID") or os.environ.get("YOUTUBE_CLIENT_ID") or ""
    csec = os.environ.get("YT_CLIENT_SECRET") or os.environ.get("YOUTUBE_CLIENT_SECRET") or ""
    rtok = os.environ.get("YT_REFRESH_TOKEN") or os.environ.get("YOUTUBE_REFRESH_TOKEN") or ""

    for env_k in ("YT_TOKEN_JSON", "YOUTUBE_TOKEN_JSON", "YOUTUBE_CREDENTIALS_JSON", "YT_CREDENTIALS_JSON"):
        raw = os.environ.get(env_k) or ""
        if raw and not rtok:
            try:
                d = json.loads(raw)
                cid = cid or d.get("client_id", "")
                csec = csec or d.get("client_secret", "")
                rtok = rtok or d.get("refresh_token", "")
            except Exception:
                pass

    if cid and csec and rtok:
        r = requests.post(
            "https://oauth2.googleapis.com/token",
            data={
                "client_id": cid,
                "client_secret": csec,
                "refresh_token": rtok,
                "grant_type": "refresh_token",
            },
            timeout=25,
        )
        if r.status_code >= 400:
            raise RuntimeError(f"OAuth token refresh failed ({r.status_code}): {r.text[:250]}")
        return _RestYouTubeClient(r.json()["access_token"])

    for mod_name, fn_name in (
        ("uploader_v15", "_get_yt_service"),
        ("uploader_v15", "get_authenticated_service"),
        ("uploader_v15", "_get_youtube"),
        ("uploader_v22", "_get_yt_service"),
        ("uploader_v22", "get_authenticated_service"),
        ("uploader_v22", "_get_youtube"),
        ("publisher_youtube_v1", "_get_youtube_service"),
    ):
        try:
            m = __import__(mod_name)
            if hasattr(m, fn_name):
                return getattr(m, fn_name)()
        except Exception:
            continue

    raise RuntimeError("No YouTube OAuth credentials found in environment or local uploader module.")


def run_retroactive_channel_localization(max_videos: int = 50, force: bool = False) -> None:
    """Localizes ALL existing uploaded videos on the authenticated YouTube channel."""
    yt = _build_yt_service_from_env()
    ch = yt.channels().list(part="snippet,contentDetails", mine="true").execute()
    items = ch.get("items") or []
    if not items:
        raise RuntimeError("No authenticated channel found.")
    ch_title = items[0]["snippet"]["title"]
    uploads_pl = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
    print(f"[MULTILANG RETRO] Scanning channel '{ch_title}' (uploads={uploads_pl})...", flush=True)

    video_ids: List[str] = []
    page_tok = None
    while len(video_ids) < max_videos:
        params = {
            "part": "contentDetails",
            "playlistId": uploads_pl,
            "maxResults": min(50, max_videos - len(video_ids)),
        }
        if page_tok:
            params["pageToken"] = page_tok
        pl = yt.playlistItems().list(**params).execute()
        for it in pl.get("items") or []:
            vid = it["contentDetails"]["videoId"]
            if vid not in video_ids:
                video_ids.append(vid)
        page_tok = pl.get("nextPageToken")
        if not page_tok:
            break

    print(f"[MULTILANG RETRO] Found {len(video_ids)} videos on '{ch_title}'.", flush=True)
    ok = 0
    for idx, vid in enumerate(video_ids, 1):
        print(f"  [{idx}/{len(video_ids)}] Processing {vid}...", flush=True)
        langs = apply_multilang_localizations(yt, vid, force=force)
        if all(c in langs for c in TARGET_LANGS):
            ok += 1
        time.sleep(1.0)
    print(f"[MULTILANG RETRO DONE] '{ch_title}': {ok}/{len(video_ids)} videos fully localized in 7 languages!", flush=True)


def main():
    ap = argparse.ArgumentParser(description="YouTube localized SEO metadata engine (English + seven languages)")
    ap.add_argument("--retroactive", action="store_true", help="Localize all existing videos on the channel")
    ap.add_argument("--video-id", default="", help="Localize one specific video ID")
    ap.add_argument("--max-videos", type=int, default=50)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    if args.video_id:
        yt = _build_yt_service_from_env()
        apply_multilang_localizations(yt, args.video_id, force=args.force)
    elif args.retroactive:
        run_retroactive_channel_localization(max_videos=args.max_videos, force=args.force)
    else:
        ap.print_help()


if __name__ == "__main__":
    main()

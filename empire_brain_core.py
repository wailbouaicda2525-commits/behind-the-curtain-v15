#!/usr/bin/env python3
"""
empire_brain_core.py — EMPIRE V30 SUPER-BRAIN CORE (All 4 YouTube Channels)
===========================================================================
1. Weekly Self-Learning AI (`winning_dna.json`):
   Analyzes real YouTube performance (views/day velocity) of last 30 videos,
   extracts Top-5 Winners vs Bottom-5 Underperformers via Groq AI, and writes
   `winning_dna.json` so every future script/title automatically improves!
2. 48-Hour Dead-Video Auto-Rescue (`Auto-Rescue A/B Swapper`):
   Detects videos aged 48h-240h underperforming vs channel median, generates a
   sharper Version-B High-CTR Title (+ optional Version-B visual thumbnail boost),
   updates YouTube live + re-localizes all 7 global languages, logs `rescued_videos.json`.
3. Shorts-to-Longform Conversion Funnel + Cross-Channel Empire Bridge:
   Auto-injects the channel's latest live Full Movie link at the top of every Short
   description (accelerating 4,000 Watch Hours!) + links sibling Empire channels.
4. `get_brain_prompt_boost()`:
   Injects live `winning_dna.json` + `hot_trends.json` + `competitor_outliers.json`
   directly into channel script & title generators!
"""

from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import os
import re
import statistics
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests

BASE_DIR = Path(__file__).resolve().parent
WINNING_DNA_FILE = BASE_DIR / "winning_dna.json"
HOT_TRENDS_FILE = BASE_DIR / "hot_trends.json"
OUTLIERS_FILE = BASE_DIR / "competitor_outliers.json"
RESCUED_FILE = BASE_DIR / "rescued_videos.json"

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODEL = "openai/gpt-oss-120b"
YT_API_BASE = "https://www.googleapis.com/youtube/v3"

EMPIRE_SIBLINGS = {
    "behind_the_curtain": [
        ("📜 History Unsealed", "https://www.youtube.com/channel/UCsY737TSMuh7KhpfzG3lFgw"),
        ("🗺️ Last Map Standing", "https://www.youtube.com/@LastMapStanding"),
    ],
    "history_unsealed": [
        ("🎬 Behind The Curtain", "https://www.youtube.com/channel/UCL-K8JsZ68sjxMLB_bPmqGw"),
        ("🗺️ Last Map Standing", "https://www.youtube.com/@LastMapStanding"),
    ],
    "last_map_standing": [
        ("🎬 Behind The Curtain", "https://www.youtube.com/channel/UCL-K8JsZ68sjxMLB_bPmqGw"),
        ("📜 History Unsealed", "https://www.youtube.com/channel/UCsY737TSMuh7KhpfzG3lFgw"),
    ],
    "watch_block_ville": [
        ("🎬 Behind The Curtain", "https://www.youtube.com/channel/UCL-K8JsZ68sjxMLB_bPmqGw"),
        ("🗺️ Last Map Standing", "https://www.youtube.com/@LastMapStanding"),
    ],
}


def _read_json(path: Path, default: Any) -> Any:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return default


def _write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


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


def _groq_json(prompt: str, max_tokens: int = 1800) -> Optional[dict]:
    key = (os.environ.get("GROQ_API_KEY") or "").strip()
    if not key:
        return None
    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36",
    }
    payload = {
        "model": GROQ_MODEL,
        "temperature": 0.45,
        "max_tokens": max_tokens,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": "Return strictly valid JSON only. No commentary."},
            {"role": "user", "content": prompt},
        ],
    }
    for att in range(3):
        try:
            r = requests.post(GROQ_URL, headers=headers, json=payload, timeout=50)
            if r.status_code == 429:
                time.sleep(6 + att * 4)
                continue
            if r.status_code >= 400:
                time.sleep(2)
                continue
            d = _extract_json_block(r.json()["choices"][0]["message"]["content"])
            if isinstance(d, dict):
                return d
        except Exception:
            time.sleep(2)
    return None


def _get_yt_access_token() -> str:
    cid = os.environ.get("YOUTUBE_CLIENT_ID") or os.environ.get("YT_CLIENT_ID") or ""
    csec = os.environ.get("YOUTUBE_CLIENT_SECRET") or os.environ.get("YT_CLIENT_SECRET") or ""
    rtok = os.environ.get("YOUTUBE_REFRESH_TOKEN") or os.environ.get("YT_REFRESH_TOKEN") or ""
    if not (cid and csec and rtok):
        raise RuntimeError("Missing YOUTUBE_CLIENT_ID/SECRET/REFRESH_TOKEN")
    r = requests.post(
        "https://oauth2.googleapis.com/token",
        data={"client_id": cid, "client_secret": csec, "refresh_token": rtok, "grant_type": "refresh_token"},
        timeout=25,
    )
    r.raise_for_status()
    return r.json()["access_token"]


def _parse_iso_duration_sec(iso_dur: str) -> int:
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso_dur or "")
    if not m:
        return 0
    return int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + int(m.group(3) or 0)


def _fetch_channel_videos_rest(access_token: str, max_videos: int = 35) -> Tuple[str, List[Dict[str, Any]]]:
    hdr = {"Authorization": f"Bearer {access_token}"}
    ch = requests.get(
        f"{YT_API_BASE}/channels",
        params={"part": "snippet,contentDetails", "mine": "true"},
        headers=hdr,
        timeout=20,
    )
    ch.raise_for_status()
    items = ch.get("items") if isinstance(ch, dict) else ch.json().get("items") or []
    if not items:
        return "Unknown", []
    ch_title = items[0]["snippet"]["title"]
    uploads_pl = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]

    vids: List[str] = []
    ptok = None
    while len(vids) < max_videos:
        params = {"part": "contentDetails", "playlistId": uploads_pl, "maxResults": min(50, max_videos - len(vids))}
        if ptok:
            params["pageToken"] = ptok
        pl = requests.get(f"{YT_API_BASE}/playlistItems", params=params, headers=hdr, timeout=20).json()
        for it in pl.get("items") or []:
            vids.append(it["contentDetails"]["videoId"])
        ptok = pl.get("nextPageToken")
        if not ptok:
            break

    if not vids:
        return ch_title, []

    details: List[Dict[str, Any]] = []
    now = dt.datetime.now(dt.timezone.utc)
    for i in range(0, len(vids), 50):
        chunk = vids[i : i + 50]
        res = requests.get(
            f"{YT_API_BASE}/videos",
            params={"part": "snippet,statistics,contentDetails,status", "id": ",".join(chunk)},
            headers=hdr,
            timeout=25,
        ).json()
        for it in res.get("items") or []:
            snip = it.get("snippet") or {}
            stats = it.get("statistics") or {}
            cd = it.get("contentDetails") or {}
            st = it.get("status") or {}
            if st.get("privacyStatus") != "public":
                continue
            pub_raw = snip.get("publishedAt") or ""
            try:
                pub_dt = dt.datetime.fromisoformat(pub_raw.replace("Z", "+00:00"))
                age_hours = max(0.5, (now - pub_dt).total_seconds() / 3600.0)
            except Exception:
                age_hours = 999.0
            dur_sec = _parse_iso_duration_sec(cd.get("duration", ""))
            is_short = dur_sec <= 185 or ("#shorts" in (snip.get("title") or "").lower())
            views = int(stats.get("viewCount") or 0)
            likes = int(stats.get("likeCount") or 0)
            comments = int(stats.get("commentCount") or 0)
            details.append({
                "id": it["id"],
                "title": snip.get("title", ""),
                "description": snip.get("description", ""),
                "categoryId": snip.get("categoryId", "22"),
                "tags": snip.get("tags") or [],
                "published_at": pub_raw,
                "age_hours": round(age_hours, 1),
                "duration_sec": dur_sec,
                "is_short": is_short,
                "views": views,
                "likes": likes,
                "comments": comments,
                "views_per_day": round(views / max(0.25, age_hours / 24.0), 1),
            })
    return ch_title, details


# ==============================================================================
# 1. PROMPT BOOST INJECTOR (Used by script & title generators across ALL 4 repos!)
# ==============================================================================
def get_brain_prompt_boost(max_chars: int = 750) -> str:
    """Returns live strategic intelligence from Winning DNA + Hot Trends + Competitor Outliers."""
    parts: List[str] = []
    dna = _read_json(WINNING_DNA_FILE, {})
    if dna.get("prompt_injection"):
        parts.append(f"WINNING CHANNEL DNA (PROVEN BY REAL VIEWS): {dna['prompt_injection']}")
    trends = _read_json(HOT_TRENDS_FILE, {})
    t_ideas = trends.get("angles") or []
    if t_ideas:
        sample = "; ".join(str(x)[:110] for x in t_ideas[:3])
        parts.append(f"LIVE BREAKING TRENDS TODAY (HIJACK IF RELEVANT): {sample}")
    outs = _read_json(OUTLIERS_FILE, {})
    o_titles = outs.get("top_outlier_patterns") or []
    if o_titles:
        sample_o = "; ".join(str(x)[:95] for x in o_titles[:2])
        parts.append(f"COMPETITOR VIRAL OUTLIER PATTERNS: {sample_o}")
    if not parts:
        return ""
    return ("\n\n" + "\n".join(parts))[:max_chars]


# ==============================================================================
# 2. SHORTS-TO-LONGFORM FUNNEL + CROSS-CHANNEL EMPIRE BRIDGE
# ==============================================================================
def enhance_description_with_funnel(
    yt,
    description: str,
    is_short: bool = False,
    brand_key: str = "",
) -> str:
    """
    Injects:
      - For Shorts: TOP link to the channel's latest live Full-Length Movie (>3 min)
        to drive 4,000 Watch Hours directly from Shorts traffic!
      - For All Videos: Subtle Cross-Channel Empire Bridge to sibling channels.
    Zero-crash: returns original description if anything fails.
    """
    desc = (description or "").strip()
    try:
        # A) Shorts -> Latest Full-Length Movie Funnel!
        if is_short and "WATCH THE FULL" not in desc.upper() and yt is not None:
            latest_vid, latest_title = _find_latest_longform_via_yt(yt)
            if latest_vid:
                funnel_header = (
                    f"🎬 WATCH THE FULL MOVIE 👉 {latest_title[:68]}\n"
                    f"https://www.youtube.com/watch?v={latest_vid}\n\n"
                )
                desc = funnel_header + desc

        # B) Cross-Channel Empire Bridge!
        siblings = EMPIRE_SIBLINGS.get(brand_key) or []
        if siblings and "MORE FROM OUR NETWORK" not in desc.upper():
            sib_lines = ["\n\n━━━━━━━━━━━━━━━━━━━━", "🌐 MORE FROM OUR NETWORK:"]
            for name, url in siblings:
                sib_lines.append(f"👉 {name}: {url}")
            desc = (desc + "\n".join(sib_lines))[:4950]
    except Exception as exc:
        print(f"[EMPIRE FUNNEL WARN] skipped safely: {exc}", flush=True)
    return desc


def _find_latest_longform_via_yt(yt) -> Tuple[str, str]:
    try:
        ch = yt.channels().list(part="contentDetails", mine=True).execute()
        items = ch.get("items") or []
        if not items:
            return "", ""
        uploads = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
        pl = yt.playlistItems().list(part="contentDetails", playlistId=uploads, maxResults=15).execute()
        vids = [it["contentDetails"]["videoId"] for it in (pl.get("items") or [])]
        if not vids:
            return "", ""
        res = yt.videos().list(part="snippet,contentDetails,status", id=",".join(vids)).execute()
        for it in res.get("items") or []:
            if (it.get("status") or {}).get("privacyStatus") != "public":
                continue
            dur = _parse_iso_duration_sec((it.get("contentDetails") or {}).get("duration", ""))
            if dur >= 240:  # >= 4 minutes = true Full-Length Movie / Documentary!
                return it["id"], (it.get("snippet") or {}).get("title", "Full Episode")
    except Exception:
        pass
    return "", ""


# ==============================================================================
# 3. WEEKLY SELF-LEARNING AI (`Winning DNA Loop` -> winning_dna.json)
# ==============================================================================
def run_weekly_winning_dna(brand_key: str, dry_run: bool = False) -> Dict[str, Any]:
    tok = _get_yt_access_token()
    ch_title, vids = _fetch_channel_videos_rest(tok, max_videos=35)
    # Exclude super-fresh <6h videos from ranking so stats are meaningful
    eligible = [v for v in vids if v["age_hours"] >= 6.0] or vids
    if not eligible:
        print(f"[WINNING DNA] No eligible videos on '{ch_title}' yet.", flush=True)
        return {}

    ranked = sorted(eligible, key=lambda x: (x["views_per_day"], x["views"]), reverse=True)
    winners = ranked[:5]
    losers = ranked[-5:] if len(ranked) >= 6 else []

    win_txt = "\n".join(f"  + {v['views']} views ({v['views_per_day']}/d) | {'SHORT' if v['is_short'] else 'LONG'} | {v['title']}" for v in winners)
    lose_txt = "\n".join(f"  - {v['views']} views ({v['views_per_day']}/d) | {'SHORT' if v['is_short'] else 'LONG'} | {v['title']}" for v in losers) or "  (not enough low performers yet)"

    prompt = (
        f"You are the Chief YouTube Growth Strategist for '{ch_title}' (brand={brand_key}).\n"
        f"Analyze the REAL performance data below and extract our Weekly Winning DNA:\n\n"
        f"TOP WINNING VIDEOS (highest views/day):\n{win_txt}\n\n"
        f"WEAKEST VIDEOS:\n{lose_txt}\n\n"
        "STRICT LANGUAGE RULE: ALL fields EXCEPT 'top_winner_summary' MUST be written in sharp, native US ENGLISH (NEVER Arabic!).\n"
        "Return ONLY valid JSON with these exact keys:\n"
        "{\n"
        '  "winning_hooks": ["3 short proven US English hook formulas"],\n'
        '  "winning_title_patterns": ["3 short high-CTR US English title patterns"],\n'
        '  "winning_topics": ["4 high-performing US English sub-topics to double down on"],\n'
        '  "avoid_patterns": ["2 weak patterns to avoid (English)"],\n'
        '  "next_week_angles": ["3 specific banger US English episode ideas for next week"],\n'
        '  "prompt_injection": "Tight 2-3 sentence US English directive to inject into AI scriptwriters next week",\n'
        '  "top_winner_summary": "1 concise Arabic sentence naming the #1 winning video & why it worked"\n'
        "}\n"
    )
    ai = _groq_json(prompt, max_tokens=1400) or {
        "top_winner_summary": f"أفضل فيديو هذا الأسبوع: {winners[0]['title'][:55]} ({winners[0]['views']} مشاهدة)",
        "winning_hooks": ["Open with an immediate shocking fact or twist in the first 2 seconds"],
        "winning_title_patterns": ["High curiosity gap + concrete number or hidden secret"],
        "winning_topics": [winners[0]["title"][:60]],
        "avoid_patterns": ["Vague or overly long titles"],
        "next_week_angles": [],
        "prompt_injection": f"Double down on the style & curiosity gap of top performer: '{winners[0]['title']}'.",
    }

    payload = {
        "channel": ch_title,
        "brand_key": brand_key,
        "updated_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "videos_analyzed": len(eligible),
        "top_winner": {"id": winners[0]["id"], "title": winners[0]["title"], "views": winners[0]["views"], "views_per_day": winners[0]["views_per_day"]},
        **ai,
    }
    if not dry_run:
        _write_json(WINNING_DNA_FILE, payload)
    print(f"[WINNING DNA OK] '{ch_title}' | Top: '{winners[0]['title'][:55]}' ({winners[0]['views']} views) | Saved={not dry_run}", flush=True)
    return payload


# ==============================================================================
# 4. 48-HOUR DEAD-VIDEO AUTO-RESCUE (`Auto-Rescue A/B Swapper`)
# ==============================================================================
def _build_version_b_thumbnail(video_id: str, badge_text: str, out_jpg: Path) -> Optional[Path]:
    """V40 GUARD: Disabled forever — NEVER download maxresdefault.jpg to stamp borders/stickers over live thumbnails."""
    return None
    # Legacy disabled below:
    try:
        from PIL import Image, ImageDraw, ImageEnhance, ImageFont

        img_bytes = None
        for q in ("maxresdefault.jpg", "sddefault.jpg", "hqdefault.jpg"):
            r = requests.get(f"https://i.ytimg.com/vi/{video_id}/{q}", timeout=15)
            if r.status_code == 200 and len(r.content) > 12000:
                img_bytes = r.content
                break
        if not img_bytes:
            return None

        im = Image.open(io.BytesIO(img_bytes)).convert("RGB").resize((1280, 720), Image.LANCZOS)
        # Subtle punchy contrast & warmth boost (distinct A/B visual signal!)
        im = ImageEnhance.Contrast(im).enhance(1.16)
        im = ImageEnhance.Color(im).enhance(1.18)
        im = ImageEnhance.Sharpness(im).enhance(1.20)

        ov = Image.new("RGBA", (1280, 720), (0, 0, 0, 0))
        dr = ImageDraw.Draw(ov)
        # Crisp crimson/gold cinema alert frame around perimeter
        dr.rectangle([0, 0, 1279, 719], outline=(255, 200, 40, 235), width=12)

        # Top-right angled high-CTR stamp (keeps center 9:16 & bottom-right timestamp 100% clear!)
        badge = re.sub(r"[^\x20-\x7E]", "", (badge_text or "THE TRUTH!")).strip().upper()[:18] or "WAIT FOR IT!"
        font = None
        for fp in (
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        ):
            if os.path.exists(fp):
                font = ImageFont.truetype(fp, 40)
                break
        font = font or ImageFont.load_default()
        tw = int(dr.textlength(badge, font=font))
        bx0 = max(44, 1230 - (tw + 52))
        dr.rounded_rectangle([bx0, 34, 1236, 106], radius=14, fill=(215, 24, 38, 245), outline=(255, 224, 102, 255), width=4)
        dr.text(((bx0 + 1236) // 2, 70), badge, font=font, fill=(255, 255, 255, 255), anchor="mm")

        final = Image.alpha_composite(im.convert("RGBA"), ov).convert("RGB")
        final.save(out_jpg, quality=93, optimize=True)
        return out_jpg
    except Exception as exc:
        print(f"[AUTO-RESCUE THUMB WARN] skipped thumb B: {exc}", flush=True)
        return None


def run_auto_rescue_48h(brand_key: str, max_rescues: int = 2, dry_run: bool = False) -> List[Dict[str, Any]]:
    tok = _get_yt_access_token()
    hdr = {"Authorization": f"Bearer {tok}", "Content-Type": "application/json"}
    ch_title, vids = _fetch_channel_videos_rest(tok, max_videos=30)
    if not vids:
        print(f"[AUTO-RESCUE] No videos found on '{ch_title}'.", flush=True)
        return []

    rescued_db: Dict[str, Any] = _read_json(RESCUED_FILE, {})
    dna = _read_json(WINNING_DNA_FILE, {})

    short_views = [v["views"] for v in vids if v["is_short"] and v["age_hours"] >= 48]
    long_views = [v["views"] for v in vids if (not v["is_short"]) and v["age_hours"] >= 48]
    med_short = statistics.median(short_views) if short_views else 300
    med_long = statistics.median(long_views) if long_views else 150

    candidates = []
    for v in vids:
        if v["id"] in rescued_db:
            continue
        if not (48.0 <= v["age_hours"] <= 240.0):
            continue
        thresh = max(120, int(0.45 * med_short)) if v["is_short"] else max(60, int(0.50 * med_long))
        if v["views"] < thresh:
            candidates.append((v, thresh))

    print(
        f"[AUTO-RESCUE] '{ch_title}' | med_short={med_short:.0f} | med_long={med_long:.0f} | candidates={len(candidates)}",
        flush=True,
    )
    if not candidates:
        return []

    rescued_now: List[Dict[str, Any]] = []
    for v, thresh in candidates[:max_rescues]:
        is_sh = v["is_short"]
        dna_hint = dna.get("prompt_injection", "")
        prompt = (
            f"You are MrBeast's YouTube CTR rescue specialist for channel '{ch_title}'.\n"
            f"This {'YouTube Short' if is_sh else 'Full-Length YouTube Video'} stalled at only {v['views']} views after {v['age_hours']:.0f}h (threshold={thresh}).\n"
            f"ORIGINAL TITLE: {v['title']}\n"
            f"DESCRIPTION EXCERPT: {v['description'][:400]}\n"
            f"CHANNEL WINNING DNA: {dna_hint}\n\n"
            "Forge a RADICALLY SHARPER Version-B Title that triggers massive curiosity gap & clicks!\n"
            "Rules:\n"
            "1. Keep title <= 82 chars (include #Shorts at the end ONLY if original had #Shorts).\n"
            "2. Do NOT use < or >.\n"
            "3. Also give a 2-3 word ALL-CAPS Version-B thumbnail alert stamp (<= 16 chars, ASCII only, e.g. 'SHOCKING TRUTH', 'WAIT FOR IT', 'EXPOSED!').\n"
            'Return ONLY valid JSON: {"new_title": "...", "thumb_badge": "...", "reason": "..."}'
        )
        res_ai = _groq_json(prompt, max_tokens=500)
        if not res_ai or not res_ai.get("new_title"):
            continue
        new_title = re.sub(r"\s+", " ", str(res_ai["new_title"]).replace("<", "(").replace(">", ")")).strip()[:92]
        if is_sh and "#shorts" in v["title"].lower() and "#shorts" not in new_title.lower():
            new_title = (new_title[:82].rstrip() + " #Shorts")[:92]
        badge = str(res_ai.get("thumb_badge") or "EXPOSED!")[:16]

        if dry_run:
            print(f"  [DRY-RUN RESCUE] {v['id']} ({v['views']} views) | OLD: '{v['title']}' -> NEW: '{new_title}' | badge='{badge}'", flush=True)
            rescued_now.append({"id": v["id"], "old_title": v["title"], "new_title": new_title, "views_before": v["views"]})
            continue

        # 1) Live-update Title on YouTube!
        snip_payload = {
            "title": new_title,
            "description": v["description"][:5000],
            "categoryId": str(v.get("categoryId") or "22"),
            "defaultLanguage": "en",
            "defaultAudioLanguage": "en",
        }
        if v.get("tags"):
            snip_payload["tags"] = v["tags"]
        up = requests.put(
            f"{YT_API_BASE}/videos",
            params={"part": "snippet"},
            headers=hdr,
            json={"id": v["id"], "snippet": snip_payload},
            timeout=25,
        )
        if up.status_code >= 400:
            print(f"  [AUTO-RESCUE ERR] {v['id']} title update HTTP {up.status_code}: {up.text[:200]}", flush=True)
            continue

        # 2) For Long-Form videos, ALSO upload a fresh Version-B Thumbnail! (Keep Shorts' custom 9:16 sardefault untouched!)
        thumb_swapped = False
        if not is_sh:
            tb_path = Path(f"/tmp/rescue_b_{v['id']}.jpg")
            if _build_version_b_thumbnail(v["id"], badge, tb_path):
                tr = requests.post(
                    f"https://www.googleapis.com/upload/youtube/v3/thumbnails/set",
                    params={"videoId": v["id"], "uploadType": "media"},
                    headers={"Authorization": f"Bearer {tok}", "Content-Type": "image/jpeg"},
                    data=tb_path.read_bytes(),
                    timeout=30,
                )
                thumb_swapped = tr.status_code < 400

        # 3) Re-localize all 7 global languages to match the brand-new Version-B Title!
        try:
            import yt_multilang_seo as ml
            yt_rest = ml._RestYouTubeClient(tok)
            ml.apply_multilang_localizations(yt_rest, v["id"], title=new_title, description=v["description"], force=True)
        except Exception as _e:
            print(f"  [AUTO-RESCUE MULTILANG WARN] {_e}", flush=True)

        rec = {
            "id": v["id"],
            "old_title": v["title"],
            "new_title": new_title,
            "views_before": v["views"],
            "thumb_swapped": thumb_swapped,
            "rescued_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        rescued_db[v["id"]] = rec
        rescued_now.append(rec)
        print(f"  [AUTO-RESCUE LIVE OK] {v['id']} ({v['views']} views) -> '{new_title}' | thumbB={thumb_swapped}", flush=True)

    if not dry_run and rescued_now:
        _write_json(RESCUED_FILE, rescued_db)
    return rescued_now


def main():
    ap = argparse.ArgumentParser(description="EMPIRE V30 Super-Brain Core (Winning DNA + 48h Auto-Rescue)")
    ap.add_argument("--mode", choices=["winning_dna", "auto_rescue", "both"], required=True)
    ap.add_argument("--brand", required=True)
    ap.add_argument("--max-rescues", type=int, default=2)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if args.mode in ("winning_dna", "both"):
        run_weekly_winning_dna(args.brand, dry_run=args.dry_run)
    if args.mode in ("auto_rescue", "both"):
        run_auto_rescue_48h(args.brand, max_rescues=args.max_rescues, dry_run=args.dry_run)


if __name__ == "__main__":
    main()

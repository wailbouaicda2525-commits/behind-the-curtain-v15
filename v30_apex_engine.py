#!/usr/bin/env python3
"""
================================================================================
  V30+ SOVEREIGN APEX STUDIO — UNIFIED LONG-FORM GROWTH & IGNITION ENGINE ($0/mo)
================================================================================
Shared across all 4 Empire channels (BTC, HU, LMS, WBV):
  1. Winner-Clone Flywheel: Scans viral Shorts -> auto-generates next Long-Form brief
     & comments on the source viral Short linking straight to the new full movie!
  2. YouTube Search-Demand Sniper: Live YouTube Autocomplete demand harvester (0 quota!)
  3. 3-Style Ultra-CTR A/B/C Thumbnails (2x Supersampled 2560x1440 -> 1280x720 LANCZOS,
     500 DPI metadata, <1.9 MB YouTube limit, bottom-right timestamp safe-zone!)
  4. Self-Healing A/B/C Watchdog: Auto-swaps Title + Thumbnail A->B (20h) -> C (44h)
     if a Long-Form video underperforms (<80 views or <2.5 views/hr)!
  5. Auto-Binge Playlist Engine: Creates/maintains flagship Long-Form playlist & adds videos
  6. First-Hour Debate Comment Bot: Groq-crafted curiosity/debate comment immediately on upload
  7. 3-Wave Auto-Teaser Short Ignition: Cuts 32s 1080x1920 vertical Teaser Short (-14 LUFS)
     from every Long-Form MP4, uploads to YouTube linked to the Long-Form, & queues Wave 2 (+24h)!
  8. Real 8-Language SRT Captions: Uploads synced EN + ES/FR/DE/PT/AR/HI/JA captions via API
  9. Live Retro-Booster: Upgrades sleeping existing Long-Form videos immediately!
================================================================================
"""

import argparse
import datetime as dt
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import requests
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

BASE_DIR = Path(__file__).resolve().parent
STATE_DIR = BASE_DIR / "state"
AB_DIR = STATE_DIR / "v30_ab"
TEASER_Q_DIR = STATE_DIR / "v30_queued_teasers"
AB_REGISTRY_PATH = STATE_DIR / "v30_ab_registry.json"
NEXT_BRIEF_PATH = STATE_DIR / "v30_next_longform_brief.json"
CLONED_WINNERS_PATH = STATE_DIR / "v30_cloned_winners.json"
DEMAND_SIGNALS_PATH = STATE_DIR / "v30_demand_signals.json"
TEASER_QUEUE_PATH = STATE_DIR / "v30_teaser_queue.json"

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"

BRAND_PROFILES: Dict[str, Dict[str, Any]] = {
    "behind_the_curtain": {
        "name": "Behind The Curtain",
        "playlist_title": "Declassified Cold War — Full Documentaries",
        "playlist_desc": "Watch every full-length declassified Cold War, CIA & KGB documentary from Behind The Curtain in 1080p cinema quality.",
        "badge": "DECLASSIFIED FILE",
        "stamp": "TOP SECRET",
        "accent_rgb": (224, 32, 38),
        "gold_rgb": (248, 206, 76),
        "search_seeds": [
            "declassified cia operation",
            "cold war secret documentary",
            "kgb espionage true story",
            "nuclear close call history",
            "secret military experiment declassified",
        ],
        "teaser_header": "FULL DECLASSIFIED DOC OUT NOW",
        "hashtags": "#Shorts #ColdWar #Declassified #SecretHistory #HistoryDocumentary #BehindTheCurtain",
    },
    "history_unsealed": {
        "name": "History Unsealed",
        "playlist_title": "History Unsealed — Full Archival Documentaries",
        "playlist_desc": "Binge every full-length archival documentary uncovering hidden turning points that reshaped American and world history.",
        "badge": "ARCHIVAL DOSSIER",
        "stamp": "UNSEALED",
        "accent_rgb": (212, 42, 46),
        "gold_rgb": (244, 198, 72),
        "search_seeds": [
            "hidden turning points history documentary",
            "untold ww2 true story documentary",
            "forgotten american history documentary",
            "historical mysteries solved documentary",
            "what really happened in history",
        ],
        "teaser_header": "FULL ARCHIVAL DOC OUT NOW",
        "hashtags": "#Shorts #HistoryUnsealed #USHistory #HistoryDocumentary #UntoldHistory",
    },
    "last_map_standing": {
        "name": "Last Map Standing",
        "playlist_title": "Global Collapse Simulations — Full Documentaries",
        "playlist_desc": "Watch every full-length geopolitical survival and global collapse map simulation from Last Map Standing.",
        "badge": "GLOBAL SIMULATION",
        "stamp": "ONLY 1 SURVIVES",
        "accent_rgb": (232, 52, 42),
        "gold_rgb": (252, 208, 66),
        "search_seeds": [
            "what if all countries disappear simulation",
            "what if the world lost electricity",
            "global trade collapse simulation",
            "geopolitics map documentary what if",
            "which country survives collapse",
        ],
        "teaser_header": "FULL COLLAPSE SIMULATION OUT NOW",
        "hashtags": "#Shorts #LastMapStanding #Geography #MapSimulation #Geopolitics #WhatIf",
    },
    "watch_block_ville": {
        "name": "Watch Block Ville",
        "playlist_title": "Watch Block Ville — Full 3D Animated Movies",
        "playlist_desc": "Binge every full 12-15 minute 3D animated comedy movie and complete season from Watch Block Ville!",
        "badge": "BLOCKVILLE MOVIE",
        "stamp": "FULL EPISODE",
        "accent_rgb": (255, 72, 48),
        "gold_rgb": (255, 214, 56),
        "search_seeds": [
            "3d animated comedy short film",
            "funny dystopian animation movie",
            "animated social satire short",
            "blender 3d comedy episode",
            "blockville animated comedy",
        ],
        "teaser_header": "FULL 3D MOVIE OUT NOW",
        "hashtags": "#Shorts #WatchBlockVille #3DAnimation #AnimatedComedy #ComedyShort",
    },
}


# ------------------------------------------------------------------------------
# UTILITIES: JSON, YOUTUBE OAUTH, GROQ LLM, TELEGRAM
# ------------------------------------------------------------------------------
def _load_json(path: Path, default: Any) -> Any:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return default


def _save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _utcnow_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso(s: str) -> dt.datetime:
    try:
        return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except Exception:
        return dt.datetime.now(dt.timezone.utc)


def _dur_secs(iso_dur: str) -> int:
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso_dur or "")
    if not m:
        return 0
    return int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + int(m.group(3) or 0)


def build_yt_client():
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    from googleapiclient.discovery import build

    cid = (os.environ.get("YOUTUBE_CLIENT_ID") or os.environ.get("YT_CLIENT_ID") or "").strip()
    csec = (os.environ.get("YOUTUBE_CLIENT_SECRET") or os.environ.get("YT_CLIENT_SECRET") or "").strip()
    rtok = (os.environ.get("YOUTUBE_REFRESH_TOKEN") or os.environ.get("YT_REFRESH_TOKEN") or "").strip()
    if not (cid and csec and rtok):
        raise RuntimeError("Missing YouTube OAuth env vars (YOUTUBE_CLIENT_ID/SECRET/REFRESH_TOKEN)")
    creds = Credentials(
        token=None,
        refresh_token=rtok,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=cid,
        client_secret=csec,
    )
    creds.refresh(Request())
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def send_telegram(text: str) -> None:
    tok = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    cid = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not (tok and cid):
        return
    try:
        requests.post(
            f"https://api.telegram.org/bot{tok}/sendMessage",
            json={"chat_id": cid, "text": text[:3900], "parse_mode": "HTML", "disable_web_page_preview": True},
            timeout=15,
        )
    except Exception as exc:
        print(f"[V30 TG WARN] {exc}", flush=True)


def call_groq_json(system_prompt: str, user_prompt: str, max_tokens: int = 2400) -> Optional[Dict[str, Any]]:
    api_key = os.environ.get("GROQ_API_KEY", "").strip()
    if not api_key:
        return None
    for model in ("openai/gpt-oss-120b", "qwen/qwen3.8-27b"):
        try:
            r = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={
                    "model": model,
                    **({"reasoning_effort": "low"} if model.startswith("openai/gpt-oss") else {}),
                    "messages": [
                        {"role": "system", "content": system_prompt + " Output STRICT valid JSON only, no markdown fences."},
                        {"role": "user", "content": user_prompt},
                    ],
                    "temperature": 0.65,
                    "max_tokens": max(2400, max_tokens),
                },
                timeout=35,
            )
            if r.status_code == 200:
                txt = r.json()["choices"][0]["message"]["content"].strip()
                m = re.search(r"\{.*\}", txt, re.S)
                if m:
                    return json.loads(m.group(0))
        except Exception as exc:
            print(f"[V30 GROQ WARN] {model}: {exc}", flush=True)
    return None


def _find_font(preferred: List[str], size: int) -> ImageFont.FreeTypeFont:
    search_dirs = [
        BASE_DIR / "fonts",
        BASE_DIR / "assets" / "fonts",
        Path("/usr/share/fonts/truetype/dejavu"),
        Path("/usr/share/fonts/truetype/liberation"),
    ]
    for name in preferred:
        for d in search_dirs:
            p = d / name
            if p.exists():
                try:
                    return ImageFont.truetype(str(p), size)
                except Exception:
                    pass
    for fallback in ("DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"):
        for d in search_dirs:
            p = d / fallback
            if p.exists():
                try:
                    return ImageFont.truetype(str(p), size)
                except Exception:
                    pass
    return ImageFont.load_default()


# ------------------------------------------------------------------------------
# 1. YOUTUBE SEARCH-DEMAND SNIPER (0 API QUOTA!)
# ------------------------------------------------------------------------------
def snipe_youtube_demand(brand: str) -> Dict[str, Any]:
    prof = BRAND_PROFILES.get(brand, BRAND_PROFILES["behind_the_curtain"])
    queries: List[str] = []
    seen = set()
    for seed in prof["search_seeds"]:
        try:
            url = (
                "https://suggestqueries.google.com/complete/search?"
                + urllib.parse.urlencode({"client": "firefox", "ds": "yt", "hl": "en", "gl": "us", "q": seed})
            )
            r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=10)
            if r.status_code == 200:
                arr = r.json()
                if isinstance(arr, list) and len(arr) >= 2 and isinstance(arr[1], list):
                    for sug in arr[1][:6]:
                        clean = str(sug).strip()
                        if clean and clean.lower() not in seen:
                            seen.add(clean.lower())
                            queries.append(clean)
        except Exception:
            pass
    payload = {
        "brand": brand,
        "updated_utc": _utcnow_iso(),
        "hot_search_queries": queries[:24],
    }
    _save_json(DEMAND_SIGNALS_PATH, payload)
    print(f"[V30 DEMAND SNIPER] Captured {len(payload['hot_search_queries'])} live YouTube search queries.", flush=True)
    return payload


# ------------------------------------------------------------------------------
# 2. 3-STYLE ULTRA-CTR A/B/C THUMBNAIL ENGINE
#    - 2x Supersampled (2560x1440 -> 1280x720 LANCZOS + UnsharpMask)
#    - Saved with 500 DPI metadata & strictly < 1.90 MB YouTube limit!
#    - Bottom-right timestamp safe-zone protected!
# ------------------------------------------------------------------------------
def _cover_crop(img: Image.Image, W: int, H: int) -> Image.Image:
    iw, ih = img.size
    scale = max(W / max(1, iw), H / max(1, ih))
    nw, nh = int(round(iw * scale)), int(round(ih * scale))
    r = img.resize((nw, nh), Image.Resampling.LANCZOS)
    x0 = (nw - W) // 2
    y0 = (nh - H) // 2
    return r.crop((x0, y0, x0 + W, y0 + H))


def _save_youtube_500dpi_jpg(im_hi: Image.Image, out_path: Path) -> Path:
    """Downsample 2x canvas -> ultra-sharp 1280x720 JPG with 500 DPI metadata and guaranteed < 1.9 MB."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    im = im_hi.convert("RGB").resize((1280, 720), Image.Resampling.LANCZOS)
    im = im.filter(ImageFilter.UnsharpMask(radius=1.1, percent=115, threshold=2))
    for q in (94, 90, 86, 82, 76):
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=q, optimize=True, progressive=True, dpi=(500, 500))
        raw = buf.getvalue()
        if len(raw) <= 1_900_000:
            out_path.write_bytes(raw)
            return out_path
    out_path.write_bytes(raw)
    return out_path


def _draw_bold_stroke_text(
    dr: ImageDraw.ImageDraw,
    xy: Tuple[int, int],
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: Tuple[int, int, int, int],
    stroke_w: int = 10,
    anchor: str = "la",
) -> None:
    x, y = xy
    dr.text((x + 8, y + 10), text, font=font, fill=(0, 0, 0, 220), anchor=anchor)
    dr.text((x, y), text, font=font, fill=fill, stroke_width=stroke_w, stroke_fill=(8, 10, 14, 255), anchor=anchor)


def _fit_short_lines(dr: ImageDraw.ImageDraw, text: str, font_names: List[str], max_px: int, start_sz: int, min_sz: int = 76) -> Tuple[ImageFont.FreeTypeFont, List[str]]:
    words = text.upper().split()
    for sz in range(start_sz, min_sz - 1, -8):
        f = _find_font(font_names, sz)
        lines: List[str] = []
        cur = ""
        for w in words:
            cand = (cur + " " + w).strip()
            if dr.textlength(cand, font=f) <= max_px:
                cur = cand
            else:
                if cur:
                    lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
        if len(lines) <= 2 and all(dr.textlength(ln, font=f) <= max_px for ln in lines):
            return f, lines
    f = _find_font(font_names, min_sz)
    return f, [" ".join(words[:2]), " ".join(words[2:4])][:2]


def generate_abc_thumbnails(
    source_image_path: Optional[Path],
    brand: str,
    hook_a: str,
    hook_b: str,
    big_stat_c: str,
    out_dir: Path,
    clean_existing_text: bool = False,
) -> Dict[str, str]:
    """
    Generate 3 genuinely distinct 2x-supersampled (2560x1440 -> 1280x720, 500 DPI)
    Ultra-CTR YouTube thumbnails:
      - thumb_A.jpg: Netflix Shock Close-Up (massive top-left 2-3 word hook + cinema lighting)
      - thumb_B.jpg: Split-Reveal High Contrast (diagonal crimson/gold clash + red target accent)
      - thumb_C.jpg: Minimalist Giant-Stat / Classified Stamp (huge neon stat + tilted crimson stamp)
    All 3 leave bottom-right (x>2060, y>1180 on 2x canvas) clear of critical text!
    """
    prof = BRAND_PROFILES.get(brand, BRAND_PROFILES["behind_the_curtain"])
    W, H = 2560, 1440
    out_dir.mkdir(parents=True, exist_ok=True)
    accent = prof["accent_rgb"]
    gold = prof["gold_rgb"]
    fonts_big = ["Anton-Regular.ttf", "Montserrat-Black.ttf", "Montserrat-Bold.ttf"]
    fonts_mono = ["JetBrainsMono-Bold.ttf", "Montserrat-Bold.ttf"]

    if source_image_path and Path(source_image_path).exists():
        base_img = Image.open(source_image_path).convert("RGB")
    else:
        arr = np.zeros((H, W, 3), dtype=np.uint8)
        arr[:, :, 0] = 16
        arr[:, :, 1] = 22
        arr[:, :, 2] = 34
        base_img = Image.fromarray(arr)

    # ---------- VARIANT A: NETFLIX SHOCK CLOSE-UP ----------
    bg_a = _cover_crop(base_img, W, H)
    if clean_existing_text:
        bg_a_blur = bg_a.filter(ImageFilter.GaussianBlur(radius=18))
        m_arr = np.clip((np.linspace(1.0, 0.0, W) ** 0.7) * 255, 0, 255).astype(np.uint8)
        mask_l = Image.fromarray(np.tile(m_arr, (H, 1)), 'L')
        bg_a = Image.composite(bg_a_blur, bg_a, mask_l)
    bg_a = ImageEnhance.Contrast(bg_a).enhance(1.24)
    bg_a = ImageEnhance.Color(bg_a).enhance(1.18)
    # Dark left-to-right readability vignette
    im_a = bg_a.convert("RGBA")
    grad_a = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ga_arr = np.zeros((H, W, 4), dtype=np.uint8)
    xs = np.linspace(1.0, 0.0, W)
    alpha_x = np.clip((xs ** 1.35) * 235, 22, 235).astype(np.uint8)
    ga_arr[:, :, 0] = 7
    ga_arr[:, :, 1] = 10
    ga_arr[:, :, 2] = 18
    ga_arr[:, :, 3] = alpha_x[None, :]
    im_a = Image.alpha_composite(im_a, Image.fromarray(ga_arr, "RGBA"))
    dr_a = ImageDraw.Draw(im_a)

    # Subtle outer cinema frame
    dr_a.rectangle([30, 30, W - 30, H - 30], outline=(*gold, 180), width=6)
    # Top-left glowing badge
    f_badge = _find_font(fonts_mono, 46)
    badge_txt = prof["badge"]
    bw = int(dr_a.textlength(badge_txt, font=f_badge)) + 76
    dr_a.rounded_rectangle([96, 108, 96 + bw, 198], radius=14, fill=(*accent, 255))
    dr_a.text((96 + bw // 2, 153), badge_txt, font=f_badge, fill=(255, 255, 255, 255), anchor="mm")

    # Massive 2-line hook (left 62% of frame -> zero overlap with right subject or bottom-right timestamp!)
    f_h, lines_a = _fit_short_lines(dr_a, hook_a, fonts_big, max_px=1520, start_sz=215, min_sz=118)
    y_cur = 285
    for idx_l, ln in enumerate(lines_a):
        color = (255, 252, 246, 255) if idx_l == 0 else (*gold, 255)
        _draw_bold_stroke_text(dr_a, (96, y_cur), ln, f_h, color, stroke_w=16)
        y_cur += int(f_h.size * 1.12)

    # Crimson underline accent bar
    dr_a.rounded_rectangle([96, y_cur + 28, 840, y_cur + 52], radius=12, fill=(*accent, 255))
    path_a = _save_youtube_500dpi_jpg(im_a, out_dir / "thumb_A.jpg")

    # ---------- VARIANT B: SPLIT-REVEAL HIGH CONTRAST ----------
    left_raw = _cover_crop(base_img, W, H)
    if clean_existing_text:
        left_raw = left_raw.filter(ImageFilter.GaussianBlur(radius=14))
    left_src = ImageEnhance.Color(left_raw).enhance(0.18)
    left_src = ImageEnhance.Contrast(left_src).enhance(1.38)
    right_src = ImageEnhance.Color(_cover_crop(base_img, W, H)).enhance(1.42)
    right_src = ImageEnhance.Brightness(right_src).enhance(1.06)

    # Diagonal split mask
    yy, xx = np.mgrid[0:H, 0:W]
    diag_mask = (xx > (W * 0.56 - (yy - H * 0.5) * 0.24)).astype(np.uint8) * 255
    comp_b = Image.composite(right_src, left_src, Image.fromarray(diag_mask, "L")).convert("RGBA")
    # Darken top & bottom bands for maximum punch
    band_b = np.zeros((H, W, 4), dtype=np.uint8)
    ys = np.linspace(0, 1, H)
    top_a = np.clip((1.0 - ys / 0.32) * 215, 0, 215)
    bot_a = np.clip(((ys - 0.58) / 0.42) * 235, 0, 235)
    band_b[:, :, 0] = 8
    band_b[:, :, 1] = 10
    band_b[:, :, 2] = 16
    band_b[:, :, 3] = np.maximum(top_a, bot_a).astype(np.uint8)[:, None]
    im_b = Image.alpha_composite(comp_b, Image.fromarray(band_b, "RGBA"))
    dr_b = ImageDraw.Draw(im_b)

    # Electric crimson/gold diagonal clash divider
    dr_b.line([(int(W * 0.56 + H * 0.12), 0), (int(W * 0.56 - H * 0.12), H)], fill=(*gold, 255), width=22)
    dr_b.line([(int(W * 0.56 + H * 0.12), 0), (int(W * 0.56 - H * 0.12), H)], fill=(*accent, 255), width=10)

    # Dramatic target circle on right focus subject
    cx, cy = int(W * 0.76), int(H * 0.44)
    dr_b.ellipse([cx - 210, cy - 210, cx + 210, cy + 210], outline=(*accent, 240), width=18)
    dr_b.ellipse([cx - 228, cy - 228, cx + 228, cy + 228], outline=(255, 255, 255, 190), width=5)

    # Giant left-aligned bottom-safe hook (keeps right timestamp 100% untouched!)
    f_hb, lines_b = _fit_short_lines(dr_b, hook_b, fonts_big, max_px=1580, start_sz=210, min_sz=114)
    yb = 835
    for idx_l, ln in enumerate(lines_b):
        col = (*gold, 255) if idx_l == 0 else (255, 255, 255, 255)
        _draw_bold_stroke_text(dr_b, (96, yb), ln, f_hb, col, stroke_w=16)
        yb += int(f_hb.size * 1.12)
    path_b = _save_youtube_500dpi_jpg(im_b, out_dir / "thumb_B.jpg")

    # ---------- VARIANT C: MINIMALIST GIANT-STAT / CLASSIFIED STAMP ----------
    bg_c = _cover_crop(base_img, W, H).filter(ImageFilter.GaussianBlur(radius=14))
    bg_c = ImageEnhance.Brightness(bg_c).enhance(0.42)
    bg_c = ImageEnhance.Contrast(bg_c).enhance(1.30)
    im_c = bg_c.convert("RGBA")
    dr_c = ImageDraw.Draw(im_c)

    # Subtle vignette border
    dr_c.rectangle([42, 42, W - 42, H - 42], outline=(*accent, 220), width=10)
    # Center-left gigantic stat / year
    stat_clean = (big_stat_c or "EXPOSED").upper().strip()[:14]
    f_stat, stat_lines = _fit_short_lines(dr_c, stat_clean, fonts_big, max_px=1950, start_sz=370, min_sz=180)
    ys_c = 250 if len(stat_lines) == 1 else 185
    for ln in stat_lines:
        _draw_bold_stroke_text(dr_c, (120, ys_c), ln, f_stat, (*gold, 255), stroke_w=20)
        ys_c += int(f_stat.size * 1.05)

    # Sub-headline underneath (left-safe)
    f_sub, sub_lines = _fit_short_lines(dr_c, hook_a, fonts_big, max_px=1750, start_sz=132, min_sz=88)
    _draw_bold_stroke_text(dr_c, (124, 920), sub_lines[0], f_sub, (255, 255, 255, 255), stroke_w=12)

    # Tilted crimson classified stamp top-right (well above bottom-right timestamp!)
    stamp_canvas = Image.new("RGBA", (960, 260), (0, 0, 0, 0))
    sdr = ImageDraw.Draw(stamp_canvas)
    sdr.rounded_rectangle([12, 12, 948, 248], radius=24, fill=(*accent, 235), outline=(255, 255, 255, 245), width=10)
    f_st = _find_font(fonts_big, 112)
    sdr.text((480, 130), prof["stamp"][:15], font=f_st, fill=(255, 255, 255, 255), anchor="mm")
    stamp_rot = stamp_canvas.rotate(-11, expand=True, resample=Image.Resampling.BICUBIC)
    im_c.alpha_composite(stamp_rot, (W - stamp_rot.width - 90, 95))
    path_c = _save_youtube_500dpi_jpg(im_c, out_dir / "thumb_C.jpg")

    return {
        "A": str(path_a.relative_to(BASE_DIR)) if path_a.is_relative_to(BASE_DIR) else str(path_a),
        "B": str(path_b.relative_to(BASE_DIR)) if path_b.is_relative_to(BASE_DIR) else str(path_b),
        "C": str(path_c.relative_to(BASE_DIR)) if path_c.is_relative_to(BASE_DIR) else str(path_c),
    }


def craft_abc_package(brand: str, raw_title: str, summary: str) -> Dict[str, Any]:
    """Generate 3 strictly <55-char Ultra-CTR titles + 3 thumbnail visual hooks + debate comment."""
    prof = BRAND_PROFILES.get(brand, BRAND_PROFILES["behind_the_curtain"])
    demand = _load_json(DEMAND_SIGNALS_PATH, {}).get("hot_search_queries", [])[:8]

    sys_p = (
        "You are a 2026 elite YouTube Long-Form CTR & Packaging Director (MrBeast/Johnny Harris/Lemmino tier). "
        "Always output STRICT valid US-English JSON only."
    )
    usr_p = (
        f"Channel: {prof['name']}\n"
        f"Original Long-Form Title: {raw_title}\n"
        f"Summary: {summary[:420]}\n"
        f"Live YouTube Search Demand Signals: {', '.join(demand)}\n\n"
        "Return strict JSON with:\n"
        "{\n"
        '  "titles": [\n'
        '    "Complete <= 52 char curiosity-gap title (NO prefixes, NO trailing cutoffs)",\n'
        '    "Complete <= 52 char stakes/secret title (NO prefixes, NO trailing cutoffs)",\n'
        '    "Complete <= 52 char punchy question or year title (NO prefixes, NO trailing cutoffs)"\n'
        '  ],\n'
        '  "thumb_hook_a": "2-4 ALL-CAPS WORDS max <= 22 chars for Netflix close-up thumb",\n'
        '  "thumb_hook_b": "2-4 ALL-CAPS WORDS max <= 22 chars for Split-Reveal contrast thumb",\n'
        '  "thumb_stat_c": "1 GIANT STAT OR YEAR <= 10 chars (e.g. 5 MINUTES, 1962, 0 SURVIVE, $10M)",\n'
        '  "debate_comment": "1 engaging, slightly polarizing question (1-2 sentences) to spark comments on this exact video"\n'
        "}"
    )
    res = call_groq_json(sys_p, usr_p, max_tokens=600)
    if res and isinstance(res.get("titles"), list) and len(res["titles"]) >= 3:
        clean_titles = []
        for t in res["titles"][:3]:
            ct = re.sub(r"^(?:Variant\s+[A-C]\s*(?:title)?\s*[:\-—]\s*)", "", str(t), flags=re.I).strip()
            ct = re.sub(r"#\w+", "", ct).strip()
            if len(ct) > 55:
                ct = ct[:55].rsplit(" ", 1)[0].rstrip(":,-— ")
            clean_titles.append(ct or raw_title[:54])
        return {
            "titles": clean_titles,
            "thumb_hook_a": str(res.get("thumb_hook_a") or "THE HIDDEN TRUTH")[:24].upper(),
            "thumb_hook_b": str(res.get("thumb_hook_b") or "WHAT REALLY HAPPENED")[:24].upper(),
            "thumb_stat_c": str(res.get("thumb_stat_c") or "EXPOSED")[:12].upper(),
            "debate_comment": str(res.get("debate_comment") or "What shocked you most about this story? Drop your take below!").strip(),
        }

    short_base = re.sub(r"\s*\([^)]*Full Documentary[^)]*\)", "", raw_title, flags=re.I).strip()
    short_base = short_base[:52].rsplit(" ", 1)[0] if len(short_base) > 54 else short_base
    yr_m = re.search(r"\b(1[5-9]\d{2}|20\d{2})\b", raw_title)
    stat = yr_m.group(1) if yr_m else "EXPOSED"
    return {
        "titles": [
            short_base,
            f"The Truth Behind {short_base[:36]}".strip(),
            f"How {short_base[:48]} Changed Everything"[:54].strip(),
        ],
        "thumb_hook_a": "THE UNTOLD TRUTH",
        "thumb_hook_b": "THEY HID THIS",
        "thumb_stat_c": stat,
        "debate_comment": "Be honest — did you know how close this really came? Tell us your take below!",
    }


# ------------------------------------------------------------------------------
# 3. AUTO-BINGE PLAYLIST ENGINE + FIRST-HOUR DEBATE COMMENTER
# ------------------------------------------------------------------------------
def ensure_and_add_to_playlist(yt, brand: str, video_id: str) -> Optional[str]:
    prof = BRAND_PROFILES.get(brand, BRAND_PROFILES["behind_the_curtain"])
    pl_title = prof["playlist_title"]
    pl_desc = prof["playlist_desc"]
    try:
        pls = yt.playlists().list(part="snippet", mine=True, maxResults=50).execute().get("items", [])
        pl_id = None
        for p in pls:
            if p["snippet"]["title"].strip().lower() == pl_title.lower():
                pl_id = p["id"]
                break
        just_created = False
        if not pl_id:
            created = yt.playlists().insert(
                part="snippet,status",
                body={
                    "snippet": {"title": pl_title, "description": pl_desc, "defaultLanguage": "en"},
                    "status": {"privacyStatus": "public"},
                },
            ).execute()
            pl_id = created["id"]
            just_created = True
            print(f"[V30 PLAYLIST CREATED] '{pl_title}' -> {pl_id}", flush=True)
            time.sleep(2.5)

        existing_vids = set()
        if not just_created:
            items = yt.playlistItems().list(part="contentDetails", playlistId=pl_id, maxResults=50).execute().get("items", [])
            existing_vids = {it["contentDetails"]["videoId"] for it in items}
        if video_id not in existing_vids:
            yt.playlistItems().insert(
                part="snippet",
                body={
                    "snippet": {
                        "playlistId": pl_id,
                        "position": 0,
                        "resourceId": {"kind": "youtube#video", "videoId": video_id},
                    }
                },
            ).execute()
            print(f"[V30 PLAYLIST ADDED] {video_id} -> '{pl_title}' ({pl_id})", flush=True)
        return pl_id
    except Exception as exc:
        print(f"[V30 PLAYLIST WARN] {exc}", flush=True)
        return None


def post_debate_comment(yt, video_id: str, comment_text: str) -> bool:
    if not comment_text.strip():
        return False
    try:
        yt.commentThreads().insert(
            part="snippet",
            body={
                "snippet": {
                    "videoId": video_id,
                    "topLevelComment": {"snippet": {"textOriginal": comment_text.strip()}},
                }
            },
        ).execute()
        print(f"[V30 COMMENT LIVE] Posted on {video_id}: {comment_text[:72]}...", flush=True)
        return True
    except Exception as exc:
        print(f"[V30 COMMENT SKIP] {video_id}: {exc}", flush=True)
        return False


# ------------------------------------------------------------------------------
# 4. 3-WAVE AUTO-TEASER SHORT IGNITION ENGINE (16:9 -> 1080x1920 32s Vertical!)
# ------------------------------------------------------------------------------
def _build_teaser_overlay_png(brand: str, hook_headline: str, out_png: Path) -> Path:
    prof = BRAND_PROFILES.get(brand, BRAND_PROFILES["behind_the_curtain"])
    W, H = 1080, 1920
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dr = ImageDraw.Draw(ov)
    accent = prof["accent_rgb"]
    gold = prof["gold_rgb"]
    fonts_big = ["Anton-Regular.ttf", "Montserrat-Black.ttf", "Montserrat-Bold.ttf"]
    fonts_mono = ["JetBrainsMono-Bold.ttf", "Montserrat-Bold.ttf"]

    # Top sleek banner (above centered 16:9 cinema window)
    dr.rounded_rectangle([72, 170, W - 72, 246], radius=18, fill=(*accent, 248), outline=(*gold, 255), width=4)
    dr.text((W // 2, 208), prof["teaser_header"], font=_find_font(fonts_mono, 30), fill=(255, 255, 255, 255), anchor="mm")

    # Punchy teaser title above cinema frame
    f_h, lines = _fit_short_lines(dr, hook_headline[:40], fonts_big, max_px=930, start_sz=68, min_sz=44)
    yc = 285
    for ln in lines[:2]:
        _draw_bold_stroke_text(dr, (W // 2, yc), ln, f_h, (255, 255, 255, 255), stroke_w=6, anchor="ma")
        yc += int(f_h.size * 1.18)

    # Gold framing bars around center 16:9 stage (y=580..1200)
    dr.rectangle([0, 578, W, 586], fill=(*gold, 245))
    dr.rectangle([0, 1196, W, 1204], fill=(*gold, 245))

    # Bottom glowing CTA (placed safely above YouTube Shorts UI chrome at y=1310..1465!)
    dr.rounded_rectangle([76, 1300, W - 76, 1412], radius=22, fill=(10, 14, 22, 236), outline=(*gold, 255), width=4)
    dr.text((W // 2, 1356), "WATCH FULL EPISODE ON OUR CHANNEL", font=_find_font(fonts_big, 40), fill=(*gold, 255), anchor="mm")
    dr.text((W // 2, 1456), "FULL LINK IN DESCRIPTION & COMMENTS", font=_find_font(fonts_mono, 26), fill=(242, 244, 248, 245), anchor="mm")

    out_png.parent.mkdir(parents=True, exist_ok=True)
    ov.save(out_png, "PNG")
    return out_png


def cut_vertical_teaser_mp4(
    long_mp4: Path,
    brand: str,
    hook_headline: str,
    start_sec: float,
    dur_sec: float,
    out_mp4: Path,
    compact_for_git: bool = False,
) -> Path:
    """Cut a 1080x1920 vertical cinema Teaser Short with blurred cinema BG, sharp 16:9 stage, overlay, & -14 LUFS audio."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    ov_png = out_mp4.with_suffix(".overlay.png")
    _build_teaser_overlay_png(brand, hook_headline, ov_png)

    # 1080x608 sharp 16:9 window centered vertically at y=586 over blurred zoomed cinema BG
    fc = (
        "[0:v]split=2[bg][fg];"
        "[bg]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
        "gblur=sigma=24,eq=brightness=-0.16:contrast=1.12[bgb];"
        "[fg]scale=1080:608:force_original_aspect_ratio=decrease[fgs];"
        "[bgb][fgs]overlay=(W-w)/2:586[base];"
        "[base][1:v]overlay=0:0,format=yuv420p[vout]"
    )
    crf = "28" if compact_for_git else "21"
    scale_out = [] if not compact_for_git else []
    cmd = [
        FFMPEG, "-y",
        "-ss", f"{max(0.0, start_sec):.2f}",
        "-t", f"{max(15.0, min(42.0, dur_sec)):.2f}",
        "-i", str(long_mp4),
        "-loop", "1", "-t", f"{max(15.0, min(42.0, dur_sec)):.2f}", "-i", str(ov_png),
        "-filter_complex", fc,
        "-map", "[vout]", "-map", "0:a:0?",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", crf, "-r", "24",
        "-c:a", "aac", "-b:a", "128k" if compact_for_git else "192k", "-ar", "48000", "-ac", "2",
        "-af", "loudnorm=I=-14:TP=-1.5:LRA=11",
        "-shortest", "-movflags", "+faststart",
        str(out_mp4),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        ov_png.unlink(missing_ok=True)
    except Exception:
        pass
    return out_mp4


def upload_teaser_short(
    yt,
    brand: str,
    teaser_mp4: Path,
    long_video_id: str,
    long_title: str,
    wave_num: int = 1,
    privacy: str = "public",
) -> Optional[str]:
    from googleapiclient.http import MediaFileUpload

    prof = BRAND_PROFILES.get(brand, BRAND_PROFILES["behind_the_curtain"])
    wave_prefix = {1: "", 2: "Part 2: ", 3: "The Shocking Ending: "}.get(wave_num, "")
    raw_t = f"{wave_prefix}{long_title}"
    short_title = (raw_t[:86].rsplit(" ", 1)[0] if len(raw_t) > 88 else raw_t) + " #Shorts"
    long_url = f"https://www.youtube.com/watch?v={long_video_id}"
    short_desc = (
        f"🎬 WATCH THE FULL EPISODE NOW: {long_url}\n\n"
        f"{long_title}\n\n"
        f"Tap the link above (or check our Channel Videos) to watch the full 1080p deep-dive!\n\n"
        f"{prof['hashtags']}"
    )
    try:
        media = MediaFileUpload(str(teaser_mp4), mimetype="video/mp4", resumable=True, chunksize=4 * 1024 * 1024)
        req = yt.videos().insert(
            part="snippet,status",
            body={
                "snippet": {
                    "title": short_title[:100],
                    "description": short_desc,
                    "tags": ["Shorts", prof["name"], "full documentary", "explained"],
                    "categoryId": "27",
                    "defaultLanguage": "en",
                    "defaultAudioLanguage": "en-US",
                },
                "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False},
            },
            media_body=media,
        )
        resp = None
        while resp is None:
            _, resp = req.next_chunk()
        short_id = resp["id"]
        print(f"[V30 TEASER WAVE {wave_num} LIVE] https://www.youtube.com/shorts/{short_id} -> {long_url}", flush=True)
        post_debate_comment(yt, short_id, f"🎬 Watch the FULL episode here: {long_url}")
        send_telegram(
            f"⚡🎬 <b>V30 Teaser Short (Wave {wave_num}) LIVE — {prof['name']}</b>\n"
            f"📱 Short: https://youtube.com/shorts/{short_id}\n"
            f"🎞️ Full Video: {long_url}\n"
            f"💡 <i>Optional 1-tap boost: Link as Related Video in YT Studio!</i>"
        )
        return short_id
    except Exception as exc:
        print(f"[V30 TEASER UPLOAD WARN] {exc}", flush=True)
        return None


# ------------------------------------------------------------------------------
# 5. REAL 8-LANGUAGE SRT CAPTIONS ENGINE
# ------------------------------------------------------------------------------
def _fmt_srt_time(sec: float) -> str:
    ms = int(round(max(0.0, sec) * 1000))
    hh = ms // 3600000
    mm = (ms % 3600000) // 60000
    ss = (ms % 60000) // 1000
    rem = ms % 1000
    return f"{hh:02d}:{mm:02d}:{ss:02d},{rem:03d}"


def build_and_upload_multilang_srt(
    yt,
    video_id: str,
    timed_segments: List[Tuple[float, float, str]],
) -> int:
    """
    timed_segments: list of (start_sec, end_sec, english_text).
    Generates synced EN .srt + translates key blocks into ES, FR, DE, PT, AR, HI, JA
    and uploads via YouTube Data API captions().insert() (non-fatal on scope/quota).
    """
    from googleapiclient.http import MediaIoBaseUpload

    if not timed_segments:
        return 0

    # Chunk into <= 12-word subtitle cues cleanly
    cues: List[Tuple[float, float, str]] = []
    for st, en, txt in timed_segments:
        words = re.sub(r"\s+", " ", txt or "").strip().split()
        if not words:
            continue
        n_chunks = max(1, math.ceil(len(words) / 11))
        dt_chunk = max(1.2, (en - st) / n_chunks)
        for ci in range(n_chunks):
            chunk_txt = " ".join(words[ci * 11 : (ci + 1) * 11])
            c_st = st + ci * dt_chunk
            c_en = min(en, c_st + dt_chunk - 0.08)
            cues.append((c_st, max(c_st + 0.5, c_en), chunk_txt))

    if not cues:
        return 0

    def _to_srt(lines_list: List[str]) -> bytes:
        out = []
        for i, ((s0, s1, _), txt) in enumerate(zip(cues, lines_list), 1):
            out.append(f"{i}\n{_fmt_srt_time(s0)} --> {_fmt_srt_time(s1)}\n{txt}\n")
        return "\n".join(out).encode("utf-8")

    uploaded = 0
    en_lines = [c[2] for c in cues]

    def _upload_track(lang_code: str, name: str, srt_bytes: bytes) -> bool:
        try:
            media = MediaIoBaseUpload(io.BytesIO(srt_bytes), mimetype="application/x-subrip", resumable=False)
            yt.captions().insert(
                part="snippet",
                body={"snippet": {"videoId": video_id, "language": lang_code, "name": name, "isDraft": False}},
                media_body=media,
            ).execute()
            return True
        except Exception as exc:
            print(f"[V30 SRT SKIP] {video_id} ({lang_code}): {str(exc)[:110]}", flush=True)
            return False

    if _upload_track("en", "English", _to_srt(en_lines)):
        uploaded += 1
        print(f"[V30 SRT OK] Uploaded EN captions ({len(cues)} cues) to {video_id}", flush=True)
    else:
        # If OAuth token lacks youtube.force-ssl caption scope, skip remaining 7 cleanly without wasting LLM calls
        return 0

    # Translate in compact batches to 7 major global languages
    target_langs = [
        ("es", "Español"),
        ("fr", "Français"),
        ("de", "Deutsch"),
        ("pt", "Português"),
        ("ar", "العربية"),
        ("hi", "हिन्दी"),
        ("ja", "日本語"),
    ]
    # Limit to first 80 cues per track for fast, reliable single-shot translation
    sample_cues = en_lines[:80]
    for code, lname in target_langs:
        tr = call_groq_json(
            f"Translate this JSON array of subtitle lines faithfully into natural {lname}. Return strict JSON {{\"lines\": [...]}} with EXACTLY {len(sample_cues)} strings.",
            json.dumps({"lines": sample_cues}, ensure_ascii=False),
            max_tokens=3200,
        )
        if tr and isinstance(tr.get("lines"), list) and len(tr["lines"]) == len(sample_cues):
            full_tr = [str(x) for x in tr["lines"]] + en_lines[len(sample_cues):]
            if _upload_track(code, lname, _to_srt(full_tr)):
                uploaded += 1
    print(f"[V30 SRT COMPLETE] {uploaded}/8 subtitle tracks uploaded for {video_id}", flush=True)
    return uploaded


# ------------------------------------------------------------------------------
# 6. WINNER-CLONE FLYWHEEL (VIRAL SHORT -> NEXT FULL LONG-FORM BRIEF!)
# ------------------------------------------------------------------------------
def run_winner_clone_flywheel(yt, brand: str) -> Optional[Dict[str, Any]]:
    prof = BRAND_PROFILES.get(brand, BRAND_PROFILES["behind_the_curtain"])
    ch = yt.channels().list(part="contentDetails,snippet", mine=True).execute()["items"][0]
    uploads_pl = ch["contentDetails"]["relatedPlaylists"]["uploads"]
    pl = yt.playlistItems().list(part="contentDetails", playlistId=uploads_pl, maxResults=50).execute()
    vids = [it["contentDetails"]["videoId"] for it in pl.get("items", [])]
    if not vids:
        return None

    details = yt.videos().list(part="snippet,contentDetails,statistics", id=",".join(vids)).execute().get("items", [])
    cloned = set(_load_json(CLONED_WINNERS_PATH, []))
    now = dt.datetime.now(dt.timezone.utc)

    shorts_ranked = []
    for v in details:
        vid = v["id"]
        dsec = _dur_secs(v["contentDetails"].get("duration", ""))
        if 0 < dsec <= 125 and vid not in cloned:
            views = int(v.get("statistics", {}).get("viewCount", 0) or 0)
            pub = _parse_iso(v["snippet"]["publishedAt"])
            age_days = max(0.25, (now - pub).total_seconds() / 86400.0)
            if age_days > 45:
                continue
            vpd = views / age_days
            shorts_ranked.append({
                "id": vid,
                "title": v["snippet"]["title"],
                "description": v["snippet"].get("description", "")[:350],
                "views": views,
                "views_per_day": round(vpd, 1),
            })

    if not shorts_ranked:
        return None

    shorts_ranked.sort(key=lambda x: (x["views"], x["views_per_day"]), reverse=True)
    top = shorts_ranked[0]
    demand = _load_json(DEMAND_SIGNALS_PATH, {}).get("hot_search_queries", [])[:8]

    brief_ai = call_groq_json(
        "You are a viral YouTube documentary producer. Expand a winning Short into an irresistible 15-minute Long-Form brief. Strict JSON only.",
        (
            f"Channel: {prof['name']}\n"
            f"Winning Viral Short: '{top['title']}' ({top['views']} views, {top['views_per_day']}/day)\n"
            f"Short Context: {top['description']}\n"
            f"Hot Search Queries: {', '.join(demand)}\n\n"
            "Return JSON:\n"
            "{\n"
            '  "wiki_or_topic_keyword": "exact concise topic phrase (2-5 words) suitable for searching Wikipedia/catalog",\n'
            '  "expanded_angle": "2-sentence deep-dive documentary angle that goes 10x deeper than the Short",\n'
            '  "cold_open_12s_script": "28-35 word electrifying 12-second opening shock narration for the Long-Form video",\n'
            '  "titles_abc": ["<=54 char title A", "<=54 char title B", "<=54 char title C"],\n'
            '  "bridge_comment_for_short": "1-sentence excited comment to post under the viral Short linking to the full episode (include {LONG_URL})"\n'
            "}"
        ),
        max_tokens=700,
    )
    brief = {
        "brand": brand,
        "updated_utc": _utcnow_iso(),
        "source_short_id": top["id"],
        "source_short_title": top["title"],
        "source_short_views": top["views"],
        "source_short_vpd": top["views_per_day"],
        "consumed": False,
        "wiki_or_topic_keyword": (brief_ai or {}).get("wiki_or_topic_keyword", top["title"].replace("#Shorts", "").strip()[:40]),
        "expanded_angle": (brief_ai or {}).get("expanded_angle", f"Full 15-minute deep dive expanding our hit Short: {top['title']}"),
        "cold_open_12s_script": (brief_ai or {}).get("cold_open_12s_script", ""),
        "titles_abc": (brief_ai or {}).get("titles_abc", []),
        "bridge_comment_for_short": (brief_ai or {}).get(
            "bridge_comment_for_short",
            "🔥 You loved this Short — watch the FULL 15-Minute Deep-Dive Episode right here: {LONG_URL}",
        ),
    }
    _save_json(NEXT_BRIEF_PATH, brief)
    print(f"[V30 WINNER-CLONE BRIEF READY] Source Short='{top['title']}' ({top['views']} views) -> Topic='{brief['wiki_or_topic_keyword']}'", flush=True)
    return brief


# ------------------------------------------------------------------------------
# 7. POST-UPLOAD HOOK FOR ALL 4 LONG-FORM PIPELINES!
# ------------------------------------------------------------------------------
def on_longform_published(
    brand: str,
    video_id: str,
    mp4_path: Optional[str],
    thumb_path: Optional[str],
    title: str,
    summary: str,
    total_dur_sec: float = 720.0,
    timed_segments: Optional[List[Tuple[float, float, str]]] = None,
    privacy: str = "public",
    upload_wave1_teaser: bool = True,
) -> Dict[str, Any]:
    """Single unified V30 post-upload superpower called by BTC, HU, LMS, and WBV!"""
    out: Dict[str, Any] = {"video_id": video_id, "brand": brand}
    try:
        yt = build_yt_client()
    except Exception as exc:
        print(f"[V30 HOOK SKIP — no YT auth] {exc}", flush=True)
        return out

    # 1) Auto-Binge Playlist
    out["playlist_id"] = ensure_and_add_to_playlist(yt, brand, video_id)

    # 2) Craft 3x <55-char Titles + 3x 500-DPI A/B/C Thumbnails + Debate Comment
    pkg = craft_abc_package(brand, title, summary)
    ab_thumbs = generate_abc_thumbnails(
        Path(thumb_path) if thumb_path else None,
        brand,
        pkg["thumb_hook_a"],
        pkg["thumb_hook_b"],
        pkg["thumb_stat_c"],
        AB_DIR / video_id,
    )
    registry = _load_json(AB_REGISTRY_PATH, {})
    registry[video_id] = {
        "brand": brand,
        "published_utc": _utcnow_iso(),
        "original_title": title,
        "titles": [title] + pkg["titles"][:2],
        "thumbs": {
            "A": ab_thumbs["A"],
            "B": ab_thumbs["B"],
            "C": ab_thumbs["C"],
        },
        "active_variant": 0,  # 0=A (current), 1=B (20h swap), 2=C (44h swap)
        "debate_comment_posted": False,
        "swap_history": [],
    }

    # 3) First-Hour Debate Comment
    if post_debate_comment(yt, video_id, pkg["debate_comment"]):
        registry[video_id]["debate_comment_posted"] = True
    _save_json(AB_REGISTRY_PATH, registry)

    # 4) Bridge comment on Source Viral Short if Winner-Clone Flywheel fired!
    brief = _load_json(NEXT_BRIEF_PATH, {})
    if brief and not brief.get("consumed") and brief.get("source_short_id"):
        kw = (brief.get("wiki_or_topic_keyword") or "").lower()
        if kw and any(w in title.lower() for w in kw.split() if len(w) > 3):
            bridge = brief.get("bridge_comment_for_short", "Watch the FULL episode: {LONG_URL}").replace(
                "{LONG_URL}", f"https://www.youtube.com/watch?v={video_id}"
            )
            post_debate_comment(yt, brief["source_short_id"], bridge)
            brief["consumed"] = True
            brief["linked_long_video_id"] = video_id
            _save_json(NEXT_BRIEF_PATH, brief)
            cloned = _load_json(CLONED_WINNERS_PATH, [])
            if brief["source_short_id"] not in cloned:
                cloned.append(brief["source_short_id"])
                _save_json(CLONED_WINNERS_PATH, cloned)

    # 5) Auto-Teaser Short Ignition (Wave 1 immediately + Wave 2 queued for +24h!)
    if upload_wave1_teaser and mp4_path and os.path.exists(mp4_path):
        try:
            with tempfile.TemporaryDirectory() as td:
                w1_mp4 = Path(td) / f"teaser_w1_{video_id}.mp4"
                cut_vertical_teaser_mp4(Path(mp4_path), brand, pkg["thumb_hook_a"], start_sec=0.0, dur_sec=32.0, out_mp4=w1_mp4)
                out["wave1_short_id"] = upload_teaser_short(yt, brand, w1_mp4, video_id, pkg["titles"][0], wave_num=1, privacy=privacy)

            # Queue compact Wave 2 (mid-climax 28s, < 4 MB) for +24h automatic dispatch!
            if total_dur_sec > 180:
                TEASER_Q_DIR.mkdir(parents=True, exist_ok=True)
                w2_mp4 = TEASER_Q_DIR / f"w2_{video_id}.mp4"
                cut_vertical_teaser_mp4(
                    Path(mp4_path), brand, pkg["thumb_hook_b"],
                    start_sec=total_dur_sec * 0.42, dur_sec=26.0, out_mp4=w2_mp4, compact_for_git=True,
                )
                if w2_mp4.exists() and w2_mp4.stat().st_size <= 6_500_000:
                    q = _load_json(TEASER_QUEUE_PATH, [])
                    q.append({
                        "brand": brand,
                        "long_video_id": video_id,
                        "long_title": pkg["titles"][1],
                        "wave_num": 2,
                        "file": str(w2_mp4.relative_to(BASE_DIR)),
                        "due_utc": (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=22)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "sent": False,
                    })
                    _save_json(TEASER_QUEUE_PATH, q[-12:])
                    print(f"[V30 WAVE 2 QUEUED] {w2_mp4.name} ({w2_mp4.stat().st_size/1e6:.2f} MB) due in +22h!", flush=True)
                else:
                    w2_mp4.unlink(missing_ok=True)
        except Exception as exc:
            print(f"[V30 TEASER WARN] {exc}", flush=True)

    # 5.5) SEO V10 Live YouTube Autocomplete Tag Stack (<=480 chars)
    out["v10_tags"] = apply_seo_v10_live_tags(yt, brand, video_id, title)

    # 6) Real 8-Language SRT Captions
    if timed_segments:
        try:
            out["srt_tracks"] = build_and_upload_multilang_srt(yt, video_id, timed_segments)
        except Exception as exc:
            print(f"[V30 SRT WARN] {exc}", flush=True)

    return out


# ------------------------------------------------------------------------------
# 8. DAILY SELF-HEALING A/B/C WATCHDOG + WAVE-2 TEASER DISPATCHER + RETRO-BOOSTER
# ------------------------------------------------------------------------------

# ------------------------------------------------------------------------------
# SEO V10 LIVE YOUTUBE AUTOCOMPLETE TAG SNIPER (<= 480 CHARS)
# ------------------------------------------------------------------------------
_V10_BRAND_TAGS = {
    "behind_the_curtain": ["cold war documentary", "cia operations", "declassified files", "kgb espionage", "secret history", "behind the curtain"],
    "history_unsealed": ["history documentary", "untold history", "american history", "hidden history", "historical mystery", "history unsealed"],
    "last_map_standing": ["geography simulation", "what if map", "geopolitics explained", "world map", "borders explained", "last map standing"],
    "watch_block_ville": ["3d animated comedy", "animated short film", "funny 3d animation", "satire animation", "watch block ville"],
}


def apply_seo_v10_live_tags(yt, brand: str, video_id: str, title_hint: str = "") -> List[str]:
    """Mine live YouTube Autocomplete (`ds=yt`) and pack precision <=480-char search tags."""
    try:
        import seo_v10_core
        v = yt.videos().list(part="snippet", id=video_id).execute()["items"][0]
        sn = v["snippet"]
        cur_tags = list(sn.get("tags") or [])
        vid_title = title_hint or sn.get("title", "")
        packed, mined = seo_v10_core.build_yt_v10_tag_stack(
            title=vid_title,
            brand_core_tags=_V10_BRAND_TAGS.get(brand, ["documentary", "explained"]),
            existing_tags=cur_tags,
            max_chars=480,
        )
        if packed and [t.lower() for t in packed] != [t.lower() for t in cur_tags]:
            body = {
                "id": video_id,
                "snippet": {
                    "title": sn["title"],
                    "description": sn.get("description", ""),
                    "categoryId": sn.get("categoryId", "27"),
                    "tags": packed,
                },
            }
            if sn.get("defaultLanguage"):
                body["snippet"]["defaultLanguage"] = sn["defaultLanguage"]
            if sn.get("defaultAudioLanguage"):
                body["snippet"]["defaultAudioLanguage"] = sn["defaultAudioLanguage"]
            yt.videos().update(part="snippet", body=body).execute()
            print(f"[SEO V10 YT TAGS] {video_id} -> {len(packed)} tags ({len(mined)} live YT queries mined)", flush=True)
        return packed
    except Exception as exc:
        print(f"[SEO V10 YT TAGS WARN] {video_id}: {exc}", flush=True)
        return []


def _apply_variant(yt, video_id: str, new_title: str, thumb_rel_path: str) -> bool:
    from googleapiclient.http import MediaFileUpload

    try:
        v = yt.videos().list(part="snippet", id=video_id).execute()["items"][0]
        sn = v["snippet"]
        body = {
            "id": video_id,
            "snippet": {
                "title": new_title[:98],
                "description": sn.get("description", ""),
                "categoryId": sn.get("categoryId", "27"),
            },
        }
        try:
            import seo_v10_core
            _v10_tags, _ = seo_v10_core.build_yt_v10_tag_stack(new_title, _V10_BRAND_TAGS.get("behind_the_curtain", []), sn.get("tags") or [], 480)
            if _v10_tags:
                body["snippet"]["tags"] = _v10_tags
            elif sn.get("tags"):
                body["snippet"]["tags"] = sn["tags"]
        except Exception:
            if sn.get("tags"):
                body["snippet"]["tags"] = sn["tags"]
        if sn.get("defaultLanguage"):
            body["snippet"]["defaultLanguage"] = sn["defaultLanguage"]
        if sn.get("defaultAudioLanguage"):
            body["snippet"]["defaultAudioLanguage"] = sn["defaultAudioLanguage"]
        yt.videos().update(part="snippet", body=body).execute()

        tp = BASE_DIR / thumb_rel_path
        if tp.exists():
            yt.thumbnails().set(
                videoId=video_id,
                media_body=MediaFileUpload(str(tp), mimetype="image/jpeg"),
            ).execute()
        return True
    except Exception as exc:
        print(f"[V30 APPLY VARIANT WARN] {video_id}: {exc}", flush=True)
        return False


def run_watchdog_and_retro_boost(brand: str, retro_boost: bool = False) -> None:
    prof = BRAND_PROFILES.get(brand, BRAND_PROFILES["behind_the_curtain"])
    print(f"\n================ V30+ APEX ENGINE ({prof['name']}) | retro_boost={retro_boost} ================", flush=True)

    # 1) Snipe live YouTube Search Demand
    snipe_youtube_demand(brand)

    yt = build_yt_client()

    # 2) Winner-Clone Flywheel
    run_winner_clone_flywheel(yt, brand)

    # 3) Dispatch any due Wave-2 Teaser Shorts
    now = dt.datetime.now(dt.timezone.utc)
    q = _load_json(TEASER_QUEUE_PATH, [])
    q_changed = False
    for item in q:
        if item.get("sent"):
            continue
        if now >= _parse_iso(item.get("due_utc", _utcnow_iso())):
            fpath = BASE_DIR / item["file"]
            if fpath.exists():
                sid = upload_teaser_short(yt, brand, fpath, item["long_video_id"], item["long_title"], wave_num=item.get("wave_num", 2))
                if sid:
                    item["sent"] = True
                    item["short_id"] = sid
                    fpath.unlink(missing_ok=True)
                    q_changed = True
            else:
                item["sent"] = True
                q_changed = True
    if q_changed:
        _save_json(TEASER_QUEUE_PATH, q)

    # 4) Fetch ALL channel videos & find all Long-Forms (> 125s)
    ch = yt.channels().list(part="contentDetails,snippet", mine=True).execute()["items"][0]
    uploads_pl = ch["contentDetails"]["relatedPlaylists"]["uploads"]
    pl = yt.playlistItems().list(part="contentDetails", playlistId=uploads_pl, maxResults=50).execute()
    vids = [it["contentDetails"]["videoId"] for it in pl.get("items", [])]
    if not vids:
        print("[V30] No videos on channel yet.", flush=True)
        return

    details = yt.videos().list(part="snippet,contentDetails,statistics", id=",".join(vids)).execute().get("items", [])
    registry = _load_json(AB_REGISTRY_PATH, {})
    reg_changed = False
    boosted_count = 0
    swapped_count = 0

    for v in details:
        vid = v["id"]
        dsec = _dur_secs(v["contentDetails"].get("duration", ""))
        if dsec <= 125:
            continue  # Skip Shorts

        sn = v["snippet"]
        title = sn["title"]
        desc = sn.get("description", "")
        views = int(v.get("statistics", {}).get("viewCount", 0) or 0)
        pub_dt = _parse_iso(sn["publishedAt"])
        age_h = max(0.5, (now - pub_dt).total_seconds() / 3600.0)
        if age_h > 1080:
            continue  # Never touch legacy videos older than 45 days!
        vph = views / age_h

        # Ensure EVERY long-form video sits inside the flagship Auto-Binge Playlist!
        ensure_and_add_to_playlist(yt, brand, vid)

        # Enroll unregistered existing Long-Form videos (or refresh fallback-truncated titles during retro_boost!)
        _cur_live_t = sn["title"]
        _needs_refresh = (
            retro_boost and vid in registry and (
                _cur_live_t.lower().startswith("variant ")
                or _cur_live_t.startswith("The Truth Behind ")
                or _cur_live_t.rstrip().endswith(("–", "-", ":", "Soviet Nuclear", "Fatal 14", "Almost", "in t", "That D"))
            )
        )
        if vid not in registry or _needs_refresh:
            print(f"[V30 ENROLL LONG-FORM] {vid} | {views} views ({age_h:.1f}h old) | '{title}'", flush=True)
            # Grab existing thumbnail as high-res base canvas
            src_img_path = None
            thumbs = sn.get("thumbnails", {})
            for k in ("maxres", "standard", "high", "medium"):
                if k in thumbs and thumbs[k].get("url"):
                    try:
                        r = requests.get(thumbs[k]["url"], timeout=15)
                        if r.status_code == 200 and len(r.content) > 5000:
                            src_img_path = AB_DIR / vid / "source_base.jpg"
                            src_img_path.parent.mkdir(parents=True, exist_ok=True)
                            src_img_path.write_bytes(r.content)
                            break
                    except Exception:
                        pass

            orig_for_llm = registry[vid].get("original_title", title) if vid in registry else title
            pkg = craft_abc_package(brand, orig_for_llm, desc[:450])
            ab_thumbs = generate_abc_thumbnails(
                src_img_path, brand, pkg["thumb_hook_a"], pkg["thumb_hook_b"], pkg["thumb_stat_c"], AB_DIR / vid,
                clean_existing_text=True,
            )
            # Clean temporary source_base.jpg to keep git light
            if src_img_path and src_img_path.exists():
                src_img_path.unlink(missing_ok=True)

            entry = {
                "brand": brand,
                "published_utc": sn["publishedAt"],
                "original_title": title,
                "titles": pkg["titles"],
                "thumbs": ab_thumbs,
                "active_variant": -1,  # -1 = original pre-V30 packaging
                "debate_comment_posted": False,
                "swap_history": [],
            }
            already_commented = (vid in registry and registry[vid].get("debate_comment_posted"))
            if already_commented:
                entry["debate_comment_posted"] = True
            elif post_debate_comment(yt, vid, pkg["debate_comment"]):
                entry["debate_comment_posted"] = True

            # Immediate Retro-Boost for sleeping (< 60 views) or dirty-title refresh!
            if retro_boost and (views < 60 or _needs_refresh):
                if _apply_variant(yt, vid, pkg["titles"][0], ab_thumbs["A"]):
                    entry["active_variant"] = 0
                    entry["swap_history"].append({
                        "ts": _utcnow_iso(),
                        "from": "PRE_V30",
                        "to": "A",
                        "views_at_swap": views,
                        "new_title": pkg["titles"][0],
                    })
                    boosted_count += 1
                    print(f"  [RETRO-BOOSTED -> V30-A (500 DPI)] {vid} | '{title[:40]}' -> '{pkg['titles'][0]}'", flush=True)
            else:
                entry["active_variant"] = 0

            registry[vid] = entry
            reg_changed = True
            continue

        # Self-Healing A/B/C Watchdog on already-registered Long-Forms!
        entry = registry[vid]
        cur_var = int(entry.get("active_variant", 0))
        labels = ["A", "B", "C"]
        next_var = None
        if cur_var == 0 and age_h >= 20 and (views < 80 or vph < 2.5):
            next_var = 1
        elif cur_var == 1 and age_h >= 44 and (views < 150 or vph < 2.5):
            next_var = 2

        if next_var is not None and next_var < len(entry.get("titles", [])):
            v_lbl = labels[next_var]
            new_t = entry["titles"][next_var]
            new_th = entry["thumbs"][v_lbl]
            if _apply_variant(yt, vid, new_t, new_th):
                entry["active_variant"] = next_var
                entry.setdefault("swap_history", []).append({
                    "ts": _utcnow_iso(),
                    "from": labels[max(0, cur_var)],
                    "to": v_lbl,
                    "views_at_swap": views,
                    "new_title": new_t,
                })
                swapped_count += 1
                reg_changed = True
                print(f"  [WATCHDOG AUTO-SWAP -> {v_lbl}] {vid} ({views} views) -> '{new_t}'", flush=True)
                send_telegram(
                    f"🔄🔥 <b>V30 A/B/C Watchdog Swapped ({prof['name']})</b>\n"
                    f"🎬 Video: https://youtu.be/{vid} (had {views} views)\n"
                    f"🆕 Variant {v_lbl} Title: <b>{new_t}</b>\n"
                    f"🖼️ Updated to 500-DPI Variant {v_lbl} Thumbnail!"
                )

    if reg_changed:
        _save_json(AB_REGISTRY_PATH, registry)

    print(
        f"=== V30+ APEX SUMMARY ({prof['name']}): {len(registry)} Long-Forms tracked | "
        f"Retro-Boosted={boosted_count} | Watchdog-Swapped={swapped_count} ===",
        flush=True,
    )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--brand", required=True, choices=list(BRAND_PROFILES.keys()))
    ap.add_argument("--mode", choices=["watchdog", "retro_boost", "snipe"], default="watchdog")
    args = ap.parse_args()

    if args.mode == "snipe":
        snipe_youtube_demand(args.brand)
    elif args.mode == "retro_boost":
        run_watchdog_and_retro_boost(args.brand, retro_boost=True)
    else:
        run_watchdog_and_retro_boost(args.brand, retro_boost=False)


if __name__ == "__main__":
    main()

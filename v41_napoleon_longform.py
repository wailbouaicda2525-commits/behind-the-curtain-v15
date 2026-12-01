"""V41 NAPOLEON 16:9 adaptive documentary engine for Behind The Curtain.

Produces one English, archive-first, caption-synchronized historical documentary
from 10 to 60 minutes. NAPOLEON PREMIUM builds sentence-aware 10–15 second visual
beats from the narration, retrieves sourced contextual stills when needed, and
renders them with a contemporary editorial design system. YouTube is the only
publication surface for this long-form profile.
"""
import os
import re
import gc
import ssl
import json
import hashlib
import time
import shutil
import argparse
import subprocess
import urllib.request
import urllib.parse
from datetime import datetime, timezone
from concurrent.futures import ProcessPoolExecutor, as_completed

try:
    import imageio_ffmpeg
    FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
except Exception:
    FFMPEG = shutil.which("ffmpeg") or "ffmpeg"

from scout_v15 import (
    _get_json, _clean_summary, fetch_extra_page_images, download_clean_images,
    stitch_esri_dark_map, _pick_origin_vector, _haversine_km,
    BTC_SECRET_CATALOG, discover_live_wiki_topic_tuple,
)
from scriptwriter_v20 import _extract_json, _trim_words
from voice_engine_v15 import synthesize_voice_v15, mix_cinema_audio_v15
from video_scout_v20 import scout_real_videos_v20
from v41_youtube_longform_uploader import upload_documentary, next_20_eastern
from v41_napoleon_ai_thumbnail import generate_napoleon_ai_thumbnail
from v41_napoleon_longform_renderer import render_v41_napoleon_longform_chapter
from v41_napoleon_visual_director import prepare_visual_beats
from v41_napoleon_runtime import (
    RuntimeBudgetError,
    build_runtime_budget,
    conform_audio_to_wav,
    require_safe_tempo,
    validate_script_word_budget,
)

SSL_CTX = ssl.create_default_context()
UA = "UnsealedArchivesV41/NAPOLEON-16X9 (https://youtube.com/@behindthecurtainworld)"

# CHANNEL 2 ('HISTORY UNSEALED') DEDICATED 36-EPISODE US/WORLD BLOCKBUSTER DEEP-DIVE CATALOG
DAILY_ARCHIVE_LONGFORM_CATALOG = [
    ("Assassination of John F. Kennedy", "1963", "DALLAS, TEXAS", 32.7793, -96.8085, "Inside the 6 Seconds in Dallas That Changed America Forever"),
    ("Attack on Pearl Harbor", "1941", "PEARL HARBOR, HAWAII", 21.365, -157.950, "Minute by Minute: The Morning That Dragged America Into WWII"),
    ("Apollo 11", "1969", "HOUSTON, TEXAS", 29.559, -95.090, "1202 Alarm: How Apollo 11 Nearly Aborted Seconds Before Landing"),
    ("Sinking of the Titanic", "1912", "NORTH ATLANTIC OCEAN", 41.732, -49.947, "The Fatal Chain of Mistakes That Sank the Unsinkable Titanic"),
    ("Normandy landings", "1944", "NORMANDY, FRANCE", 49.370, -0.880, "D-Day Declassified: The Logistics and Deception Behind June 6, 1944"),
    ("Cuban Missile Crisis", "1962", "WASHINGTON & HAVANA", 23.114, -82.367, "13 Days on the Brink: How Close the World Came to Nuclear Extinction"),
    ("Watergate scandal", "1972", "WASHINGTON, D.C.", 38.900, -77.055, "The Midnight Break-In That Brought Down an American President"),
    ("Wall Street crash of 1929", "1929", "NEW YORK CITY, USA", 40.707, -74.011, "Black Tuesday: How Wall Street Collapsed and Triggered the Great Depression"),
    ("Space Shuttle Challenger disaster", "1986", "CAPE CANAVERAL, FLORIDA", 28.573, -80.649, "73 Seconds After Liftoff: The Ignored Warnings Behind Challenger"),
    ("Hindenburg disaster", "1937", "LAKEHURST, NEW JERSEY", 40.033, -74.353, "34 Seconds in New Jersey: What Really Destroyed the Hindenburg"),
    ("Sinking of the RMS Lusitania", "1915", "CELTIC SEA, IRELAND", 51.417, -8.550, "18 Minutes to Sink: The Torpedo That Shifted World War I"),
    ("Operation Eagle Claw", "1980", "DESERT ONE, IRAN", 33.073, 55.892, "Desert One: Inside the Secret U.S. Hostage Rescue Mission Gone Wrong"),
    ("Isabella Stewart Gardner Museum theft", "1990", "BOSTON, MASSACHUSETTS", 42.338, -71.099, "81 Minutes in Boston: The $500 Million Art Heist Never Solved"),
    ("Great Brink's Robbery", "1950", "BOSTON, MASSACHUSETTS", 42.366, -71.055, "The Crime of the Century: Inside the 1950 Boston Armored Vault Heist"),
    ("1906 San Francisco earthquake", "1906", "SAN FRANCISCO, CALIFORNIA", 37.775, -122.419, "5:12 AM: The Earthquake and 3-Day Firestorm That Rebuilt San Francisco"),
    ("Great Chicago Fire", "1871", "CHICAGO, ILLINOIS", 41.878, -87.630, "30 Hours of Fire: How Chicago Burned to the Ground in 1871"),
    ("Hoover Dam", "1931", "BLACK CANYON, NEVADA", 36.016, -114.738, "Taming the Colorado: The Extreme Engineering Behind Hoover Dam"),
    ("Panama Canal", "1914", "PANAMA ISTHMUS", 9.080, -79.680, "Dividing Two Continents: The Impossible Construction of the Panama Canal"),
    ("First transcontinental railroad", "1869", "PROMONTORY SUMMIT, UTAH", 41.618, -112.548, "1,912 Miles of Iron: The Race That Connected America Coast to Coast"),
    ("Dyatlov Pass incident", "1959", "URAL MOUNTAINS, USSR", 61.755, 59.463, "Dead Mountain: Re-Examining the Mysterious 1959 Ural Expedition"),
    ("Tunguska event", "1908", "SIBERIA, RUSSIA", 60.886, 101.894, "80 Million Flattened Trees: The Mystery Blast of 1908"),
    ("Roanoke Colony", "1590", "ROANOKE ISLAND, USA", 35.937, -75.710, "CROATOAN: Inside America's Oldest Unsolved Colonial Mystery"),
    ("Discovery of the tomb of Tutankhamun", "1922", "VALLEY OF THE KINGS, EGYPT", 25.740, 32.601, "Wonderful Things: Inside the 1922 Opening of King Tut's Sealed Tomb"),
    ("Eruption of Mount Vesuvius in 79 AD", "79", "POMPEII, ITALY", 40.750, 14.487, "24 Hours in Pompeii: Reconstructing the Ancient Eruption Hour by Hour"),
    ("1980 eruption of Mount St. Helens", "1980", "SKAMANIA COUNTY, WASHINGTON", 46.191, -122.195, "8:32 AM in Washington: The Morning Mount St. Helens Blew Apart"),
    ("Battle of Gettysburg", "1863", "GETTYSBURG, PENNSYLVANIA", 39.812, -77.225, "Three Days in July: Inside the Turning Point of the American Civil War"),
    ("Golden Gate Bridge", "1937", "SAN FRANCISCO, CALIFORNIA", 37.819, -122.478, "Impossible Steel: How Workers Built the Golden Gate Bridge"),
    ("Wright brothers", "1903", "KITTY HAWK, NORTH CAROLINA", 36.017, -75.667, "12 Seconds in North Carolina: How Two Brothers Solved Human Flight"),
    ("Apollo 8", "1968", "HOUSTON, TEXAS", 29.559, -95.090, "Earthrise 1968: NASA's Most Audacious Gamble to Orbit the Moon"),
    ("Voyager program", "1977", "PASADENA, CALIFORNIA", 34.200, -118.171, "The Grand Tour: How Two 1977 Probes Escaped the Solar System"),
    ("Amelia Earhart", "1937", "HOWLAND ISLAND, PACIFIC", 0.806, -176.618, "Last Transmission: Inside the Search for Amelia Earhart"),
    ("California Gold Rush", "1848", "COLOMA, CALIFORNIA", 38.800, -120.892, "1849: How a Single Flake of Gold Transformed the American West"),
    ("Louisiana Purchase", "1803", "NEW ORLEANS, LOUISIANA", 29.951, -90.071, "Three Cents an Acre: The Secret Diplomacy That Doubled America"),
    ("Spirit of St. Louis", "1927", "LONG ISLAND TO PARIS", 40.727, -73.605, "33.5 Hours Alone: Charles Lindbergh's Impossible Flight Across the Atlantic"),
    ("SS Edmund Fitzgerald", "1975", "LAKE SUPERIOR, USA", 46.998, -85.110, "The Wreck of the Edmund Fitzgerald: Reconstructing the Final Storm"),
    ("ARPANET", "1969", "LOS ANGELES, CALIFORNIA", 34.069, -118.443, "LO: Inside the Cold War Computer Network That Invented the Internet"),
]

OUTLINE_SYSTEM_PROMPT_V20 = """You are the executive showrunner for a premium editorial, archive-led YouTube history documentary targeting Tier-1 US audiences.
Given a verified historical topic and its real Wikipedia section map, design a gripping multi-chapter documentary blueprint with the EXACT target chapter count requested.
Favor the human perspective, precise chronology and meaningful primary-source evidence over sensationalism.
Each chapter title MUST be vivid, concrete and chronological (e.g. 'The buses on the hill', 'Six seconds in Dallas', 'The secret cable', 'Adenauer in Moscow'), never generic filler.

VIRAL CTR THUMBNAIL + TITLE SYNERGY RULES:
- `thumb_white` + `thumb_red` MUST total ONLY 3 to 4 GIANT PUNCHY WORDS (never a full sentence, never repeating the YouTube title!).
- Create an irresistible curiosity gap between the YouTube title and the 3-4 word miniature headline!
- `thumb_teaser` is a razor-sharp 3-5 word curiosity strip for the bottom of the thumbnail (<= 34 chars, ALL CAPS, e.g. 'BURIED FOR 40 YEARS' or 'THE UNTOLD TRUE ARCHIVE').

Return ONLY valid JSON:
{
  "video_title": "High-CTR US YouTube Browse Title 42-68 chars STRICT MAX (MUST end on a complete phrase, NEVER cut off on 'The/That/Of/In') — MUST use a concrete human/everyday-life documentary hook (e.g. 'What Daily Life Was Really Like in ... (1945–1958)', 'What Ordinary People Really Ate in ...', 'Why Surviving ... Was Nearly Impossible'). STRICTLY FORBID vague clichés ('Changed the Fate of a Nation') or boring textbook quiz questions ('1956: How Deep Was...')!",
  "thumb_white": "FIRST 1-3 SHORT WHITE WORDS <= 16 chars (ALL CAPS, e.g. 'THE CIA STOLE A' or '3 SECONDS TO')",
  "thumb_red": "1-2 EXPLOSIVE POWER WORDS <= 13 chars (ALL CAPS, e.g. 'SOVIET SUB' or 'EXTINCTION')",
  "thumb_stamp": "SHORT ARCHIVAL STAMP <= 16 chars (ALL CAPS, e.g. 'CIA ARCHIVE' or 'DECLASSIFIED')",
  "thumb_pill": "SHORT YEAR/DATE TAG <= 14 chars (e.g. '1968 -> 1974' or 'OCT 1962')",
  "thumb_teaser": "CURIOSITY TEASER STRIP <= 34 chars (ALL CAPS, e.g. 'BURIED IN VAULTS FOR 40 YEARS')",
  "video_queries_broll": [
    "1-2 concrete visual nouns for Pixabay B-roll matching this EXACT era/setting",
    "1-2 concrete visual nouns for tension/atmosphere",
    "1-2 concrete visual nouns for investigation/command",
    "1-2 concrete visual nouns for climax/aftermath"
  ],
  "tags": ["history documentary", "full documentary", "us history", "6-10 high-RPM SEO tags"],
  "outline": [
    {"chapter_title": "100% UNIQUE Vivid YouTube Chapter Title <= 40 chars (NEVER repeat any chapter title!)", "focus": "1-sentence investigative angle for this chapter"}
  ]
}"""

CHAPTER_SYSTEM_PROMPT_V20 = """You are writing ONE deep narrative chapter of a premium editorial history documentary with sourced, narration-led visuals.
RULES:
1. STRICTLY factual and grounded in the provided verified historical dossier. Plain spoken English ONLY inside narration (NO brackets, NO stage directions, NO markdown, NO hashtags). NEVER invent quotations, dialogue, thoughts, weather, sensory details or documents absent from the dossier.
2. Obey the exact SPOKEN WORD BUDGET supplied with this chapter. The runtime is planned before narration: normally 60–105 seconds per chapter. Use vivid but restrained investigative storytelling, exact dates, real names, real numbers, human tension, and a smooth transition into the next chapter. Never pad merely to hit a word count.
3. IF THIS IS CHAPTER 1 (OPENING CHAPTER): NEVER start with "Welcome", "In history", "On this day", or dry background! Open on a specific documented moment, place or human detail, establish a genuine historical question, then widen naturally into context. Avoid melodramatic doom and generic open-loop clichés.
4. Give the picture editor natural visual anchors throughout the prose: named people, specific places, physical objects, vehicles, letters, reports, maps and verified figures. Every few sentences should contain a concrete anchor supported by the dossier, but NEVER mention camera directions or what image to display.
5. Return ONLY valid JSON matching this EXACT schema:
{
  "chapter_title": "Vivid Clickable YouTube Chapter Title <= 40 chars",
  "hook_top": "2-3 WORD DRAMATIC CHAPTER SLAM (ALL CAPS)",
  "hook_sub": "SHORT CONTEXT LINE <= 32 chars (ALL CAPS)",
  "hook_teaser": "CURIOSITY OPEN-LOOP STRIP <= 40 chars (ALL CAPS)",
  "newspaper_headline": "DRAMATIC 4-6 WORD ARCHIVE HEADLINE (ALL CAPS)",
  "narration": "Deeply engaging factual chapter narration inside the exact spoken-word budget supplied in the user prompt; plain spoken English, vivid storytelling, zero filler.",
  "polaroid_caption": "ARCHIVAL EVIDENCE CAPTION <= 42 chars (ALL CAPS)",
  "stamp_line1": "1-2 WORD RED STAMP (ALL CAPS)",
  "stamp_line2": "SHORT SUB-STAMP <= 22 chars (ALL CAPS)",
  "forensic_header": "CLASSIFIED DOSSIER HEADER <= 38 chars (ALL CAPS)",
  "forensic_lines": [
    "LINE 1: Key verified date/codename <= 42 chars",
    "LINE 2: Key verified turning point <= 42 chars",
    "LINE 3: Key verified aftermath/fact <= 42 chars"
  ],
  "split_left_label": "LABEL A <= 18 chars (ALL CAPS)",
  "split_right_label": "LABEL B <= 18 chars (ALL CAPS)",
  "climax_stat_label": "EYEBROW <= 26 chars (ALL CAPS)",
  "climax_stat_big": "PUNCHY NUMBER/YEAR <= 18 chars (ALL CAPS)",
  "climax_stat_sub": "CONTEXT <= 38 chars (ALL CAPS)"
}"""


def _fetch_full_wiki_sections(wiki_title):
    api = "https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode({
        "action": "query", "titles": wiki_title, "prop": "extracts",
        "explaintext": "1", "format": "json"
    })
    data = _get_json(api, timeout=25)
    full_text = ""
    for p in data.get("query", {}).get("pages", {}).values():
        full_text = p.get("extract") or ""
        break

    skip_heads = {
        "see also", "references", "notes", "bibliography", "further reading",
        "external links", "sources", "citations", "footnotes", "explanatory notes",
        "gallery", "in popular culture", "memorials", "commemoration",
    }
    sections = []
    cur_head = "Introduction"
    cur_lines = []
    for line in full_text.splitlines():
        m = re.match(r"^==+\s*(.+?)\s*==+$", line.strip())
        if m:
            body = re.sub(r"\s+", " ", " ".join(cur_lines)).strip()
            if len(body) > 120 and cur_head.lower() not in skip_heads:
                sections.append((cur_head, body))
            cur_head = m.group(1).strip()
            cur_lines = []
        else:
            if line.strip():
                cur_lines.append(line.strip())
    body = re.sub(r"\s+", " ", " ".join(cur_lines)).strip()
    if len(body) > 120 and cur_head.lower() not in skip_heads:
        sections.append((cur_head, body))
    return sections


def _fetch_linked_titles(wiki_title, limit=10):
    try:
        api = "https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode({
            "action": "query", "titles": wiki_title, "prop": "links",
            "plnamespace": "0", "pllimit": "30", "format": "json"
        })
        data = _get_json(api, timeout=12)
        titles = []
        for p in data.get("query", {}).get("pages", {}).values():
            for lk in p.get("links", []):
                t = lk.get("title", "")
                if t and not any(b in t.lower() for b in ("list of", "isbn", "identifier", "archive", "category", "disambiguation")):
                    titles.append(t)
        return titles[:limit]
    except Exception:
        return []


def compute_adaptive_chapters(sections, forced_chapters=0, target_seconds=None):
    """Derive chapter count from a 10–60 minute runtime and 60–105 s chapters."""
    return build_runtime_budget(
        sections, forced_chapters=forced_chapters, target_seconds=target_seconds,
    )["chapter_count"]


def write_v41_source_ledger(clips, path, dossier):
    rows = []
    for item in clips or []:
        if isinstance(item, dict):
            rows.append({k: item.get(k) for k in (
                "path", "source", "url", "source_url", "description_url", "license",
                "license_url", "credit", "tag", "query", "layout", "beat_start",
                "beat_end", "is_archival", "exact_story", "contextual", "reconstruction",
            ) if k in item})
        else:
            rows.append({"path": str(item), "source": "archive"})
    payload = {
        "system": "V41",
        "format": "NAPOLEON 16:9",
        "channel": "Behind The Curtain",
        "subject": dossier.get("wiki_title"),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "clips": rows,
    }
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(payload, open(path, "w"), indent=2)


def scout_deep_documentary_v20(cfg, topic_override=None, forced_chapters=0, history_path="state/longform_log.json", work_dir="/tmp/v41_napoleon_longform", target_seconds=None):
    os.makedirs(work_dir, exist_ok=True)
    used_ids = set()
    if os.path.exists(history_path):
        try:
            used_ids = {item["id"] for item in json.load(open(history_path))}
        except Exception:
            pass

    catalog = BTC_SECRET_CATALOG if cfg["mode"] == "behind_the_curtain" else DAILY_ARCHIVE_LONGFORM_CATALOG
    chosen = None
    if topic_override:
        for item in catalog:
            if topic_override.lower() in item[0].lower():
                chosen = item
                break
    if chosen is None:
        for item in catalog:
            cid = f"doc:{re.sub(r'[^a-z0-9]+', '_', item[0].lower())}"
            if cid not in used_ids:
                chosen = item
                break
    if chosen is None:
        print(f"[V41 INFINITE LONGFORM] Curated catalog finished ({len(catalog)} episodes); engaging live verified discovery...")
        for _ in range(12):
            live_t = discover_live_wiki_topic_tuple(
                cfg["mode"], used_ids, min_summary_chars=320,
                require_deep=True, id_prefix="doc",
            )
            if not live_t:
                continue
            live_id = f"doc:{re.sub(r'[^a-z0-9]+', '_', live_t[0].lower())}"
            if live_id not in used_ids:
                chosen = live_t
                break
            used_ids.add(live_id)
    if chosen is None:
        raise RuntimeError("V41 infinite discovery could not find a new verified long-form topic; refusing to repeat old content")

    wiki_title, year_str, loc_label, lat, lon, hook_hint = chosen
    doc_id = f"doc:{re.sub(r'[^a-z0-9]+', '_', wiki_title.lower())}"
    yr_m = re.search(r"\d+", str(year_str))
    yr_int = int(yr_m.group(0)) if yr_m else 1969

    api_sum = "https://en.wikipedia.org/api/rest_v1/page/summary/" + urllib.parse.quote(wiki_title.replace(" ", "_"))
    p_sum = _get_json(api_sum, timeout=15)
    summary_text = _clean_summary(p_sum.get("extract") or hook_hint)
    coords = p_sum.get("coordinates") or {}
    if "lat" in coords and "lon" in coords:
        lat, lon = float(coords["lat"]), float(coords["lon"])
    sections = _fetch_full_wiki_sections(wiki_title)
    runtime_budget = build_runtime_budget(
        sections, forced_chapters=forced_chapters, target_seconds=target_seconds,
    )
    target_chapters = runtime_budget["chapter_count"]

    img_urls = []
    seen_keys = set()

    def _add_u(u):
        if not u or u.lower().endswith((".svg", ".gif")):
            return
        base = re.sub(r"^\d+px-", "", u.split("?")[0].split("/")[-1].lower())
        if base not in seen_keys:
            seen_keys.add(base)
            img_urls.append(u)

    src0 = (p_sum.get("originalimage") or {}).get("source") or (p_sum.get("thumbnail") or {}).get("source")
    _add_u(src0)
    target_imgs = min(140, max(30, target_chapters * 3))
    search_titles = [wiki_title] + _fetch_linked_titles(wiki_title, limit=16)
    for start in range(0, len(search_titles), 4):
        for u in fetch_extra_page_images(search_titles[start:start + 4], max_imgs=18):
            _add_u(u)
        if len(img_urls) >= target_imgs * 2 or start >= 12:
            break

    imgs_dir = os.path.join(work_dir, "images")
    if os.path.exists(imgs_dir):
        for fn in os.listdir(imgs_dir):
            os.remove(os.path.join(imgs_dir, fn))
    saved_image_records = download_clean_images(
        img_urls, imgs_dir, target_count=target_imgs, return_records=True,
    )
    saved_imgs = [row["path"] for row in saved_image_records]
    minimum_images = min(target_imgs, max(16, target_chapters * 2))
    if len(saved_imgs) < minimum_images:
        raise RuntimeError(
            f"Insufficient sourced images for {target_chapters} chapters: {len(saved_imgs)} found, "
            f"{minimum_images} required. Refusing to stretch a tiny image pool across a long runtime."
        )

    olat, olon, oname = _pick_origin_vector(lat, lon)
    dist_km = _haversine_km(olat, olon, lat, lon)
    macro_png, mpx, mpy, mmw, mmh = stitch_esri_dark_map(lat, lon, os.path.join(work_dir, "map_macro.png"), zoom=4, cols=6, rows=5)
    local_png, lpx, lpy, lmw, lmh = stitch_esri_dark_map(lat, lon, os.path.join(work_dir, "map_local.png"), zoom=8, cols=6, rows=6)

    now = datetime.now(timezone.utc)
    total_chars = sum(len(b) for _, b in sections)
    wiki_page_url = p_sum.get("content_urls", {}).get("desktop", {}).get("page", "")
    dossier = {
        "id": doc_id,
        "wiki_title": wiki_title,
        "title": wiki_title,
        "wiki_url": wiki_page_url,
        "channel_name": cfg["channel_name"],
        "mode": cfg["mode"],
        "date_label": f"FULL DOCUMENTARY • {yr_int}",
        "display_date": str(yr_int),
        "month": now.month,
        "day": now.day,
        "month_name": now.strftime("%B"),
        "year": yr_int,
        "hook_hint": hook_hint,
        "summary": summary_text,
        "sections": sections,
        "target_chapters": target_chapters,
        "runtime_budget": runtime_budget,
        "total_dossier_chars": total_chars,
        "location": loc_label.upper()[:30],
        "lat": round(lat, 4),
        "lon": round(lon, 4),
        "origin_name": oname,
        "dist_km": dist_km,
        "images": saved_imgs,
        "image_records": saved_image_records,
        "map_macro": {"path": macro_png, "px": mpx, "py": mpy, "w": mmw, "h": mmh},
        "map_local": {"path": local_png, "px": lpx, "py": lpy, "w": lmw, "h": lmh},
        "sources": [wiki_page_url],
    }
    print(f"[V41 DEEP SCOUT OK] [{yr_int}] {wiki_title} | {total_chars:,} chars -> {target_chapters} chapters | {len(saved_imgs)} archival photos")
    return dossier


def _call_llm_json_v20(system_prompt, user_prompt, timeout=55):
    """2026 Verified Priority: Groq (qwen/qwen3.8-27b -> openai/gpt-oss-120b) -> Gemini."""
    groq_key = os.environ.get("GROQ_API_KEY", "").strip()
    gem_key = os.environ.get("GEMINI_API_KEY", "").strip()

    if groq_key:
        url = "https://api.groq.com/openai/v1/chat/completions"
        for model in ("openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b"):
            payload = {
                "model": model,
                "temperature": 0.72,
                "max_tokens": 4200,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            }
            if "gpt-oss" in model:
                payload["reasoning_effort"] = "low"
            else:
                payload["response_format"] = {"type": "json_object"}
            req = urllib.request.Request(
                url, data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {groq_key}", "User-Agent": UA},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as r:
                    data = json.loads(r.read().decode("utf-8"))
                return _extract_json(data["choices"][0]["message"].get("content", "")), f"groq:{model}"
            except Exception as e:
                print(f"[V41 LONGFORM LLM] Groq {model} skipped: {e}")

    if gem_key:
        for model in ("gemini-2.5-flash", "gemini-2.0-flash"):
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={gem_key}"
            payload = {
                "contents": [{"parts": [{"text": f"{system_prompt}\n\n{user_prompt}"}]}],
                "generationConfig": {"temperature": 0.72, "responseMimeType": "application/json"},
            }
            req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json", "User-Agent": UA}, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as r:
                    data = json.loads(r.read().decode("utf-8"))
                return _extract_json(data["candidates"][0]["content"]["parts"][0]["text"]), f"gemini:{model}"
            except Exception as e:
                print(f"[V41 LONGFORM LLM] Gemini {model} skipped: {e}")
    return None, None


def _slice_dossier_into_buckets(dossier, n_ch):
    sec_list = dossier["sections"] or [("Overview", dossier["summary"])]
    flat_sents = []
    for head, body in sec_list:
        clean = re.sub(r"\([^)]*\)|\[\d+\]", "", body)
        clean = re.sub(r"\s+", " ", clean).strip()
        sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", clean) if 32 <= len(s.strip()) <= 280]
        for s in sents:
            flat_sents.append((head, s))
    if not flat_sents:
        flat_sents = [("Overview", dossier["summary"])]
    buckets = []
    tot = len(flat_sents)
    for i in range(n_ch):
        a = int(i * tot / n_ch)
        b = int((i + 1) * tot / n_ch) if i < n_ch - 1 else tot
        chunk = flat_sents[a:b] or flat_sents[max(0, a - 4):min(tot, a + 4)] or flat_sents[:6]
        buckets.append(chunk)
    return buckets


def _clean_doc_title_v20(txt, year=None, max_c=92):
    """V20.7.2: Guarantees complete YouTube documentary titles with ZERO mid-word cutoff or unclosed '('."""
    s = re.sub(r"\s+", " ", str(txt or "")).strip(" ,.;:-–—")
    if len(s) > max_c:
        # Try replacing '(YYYY Full Documentary)' with clean '(YYYY)' first
        s2 = re.sub(r"\s*\((\d{4})\s+Full\s+Documentary\)\s*$", r" (\1)", s, flags=re.I)
        if len(s2) <= max_c:
            s = s2
        else:
            no_par = re.sub(r"\s*\([^)]*\)\s*$", "", s).strip(" ,.;:-–—")
            if 28 <= len(no_par) <= max_c:
                s = no_par
            else:
                s = _trim_words(s, max_c)
    if s.count("(") > s.count(")"):
        s = s.rsplit("(", 1)[0].strip(" ,.;:-–—")
    if s.count("[") > s.count("]"):
        s = s.rsplit("[", 1)[0].strip(" ,.;:-–—")
    dangling = {"a", "an", "the", "of", "in", "to", "for", "with", "and", "or", "by", "from", "on", "at", "that", "who", "which", "full"}
    parts = s.split()
    while len(parts) > 3 and parts[-1].lower().strip(".,:;-–—") in dangling:
        parts.pop()
    out = " ".join(parts).strip(" ,.;:-–—")
    if year and str(year) not in out and len(out) + len(str(year)) + 3 <= max_c:
        out = f"{out} ({year})"
    return out


def _dedupe_chapter_titles_v20(chapters):
    """V20.7.2: Guarantees 100% UNIQUE clickable YouTube Chapter labels (ZERO repeated headings like 'Construction' x3!)."""
    phase_suffixes = [
        "The Breakthrough",
        "Inside the Operation",
        "Rising Tension",
        "The Turning Point",
        "Hidden Complications",
        "Point of No Return",
        "The Fallout",
        "Declassified Aftermath",
    ]
    dangling = {"a", "an", "the", "of", "in", "to", "for", "with", "and", "or", "by", "from", "on", "at"}

    def _clean_prefix(txt, lim):
        p = _trim_words(txt, lim).split()
        while len(p) > 1 and p[-1].lower().strip(".,:;-–—") in dangling:
            p.pop()
        return " ".join(p)

    seen = {}
    used_norm = set()
    for idx, ch in enumerate(chapters):
        base = re.sub(r"\s+", " ", str(ch.get("chapter_title") or f"Chapter {idx + 1}")).strip(" ,.;:-–—")
        norm = base.lower()
        if norm not in used_norm:
            used_norm.add(norm)
            seen[norm] = 1
            ch["chapter_title"] = _trim_words(base, 42)
            continue

        seen[norm] = seen.get(norm, 1) + 1
        occ = seen[norm]
        narr = str(ch.get("narration") or "")
        yr_m = re.search(r"\b(1[5-9]\d{2}|20[0-2]\d)\b", narr)
        cand = ""
        if yr_m and yr_m.group(1) not in base:
            cand = f"{_clean_prefix(base, 22)}: {yr_m.group(1)} Escalation"
        if not cand or cand.lower() in used_norm:
            suf = phase_suffixes[(occ - 2 + idx) % len(phase_suffixes)]
            cand = f"{_clean_prefix(base, 18)}: {suf}"
        if cand.lower() in used_norm:
            cand = f"{_clean_prefix(base, 26)} — Part {occ}"
        ch["chapter_title"] = _trim_words(cand, 42)
        used_norm.add(ch["chapter_title"].lower())
    return chapters


def _fallback_adaptive_script_v20(dossier):
    budget = dossier.get("runtime_budget") or build_runtime_budget(dossier.get("sections") or [])
    n_ch = budget["chapter_count"]
    buckets = _slice_dossier_into_buckets(dossier, n_ch)
    arc_names = [
        "The Opening Mystery", "Hidden Origins", "The Secret Blueprint", "Escalation",
        "Behind Closed Doors", "Critical Countdown", "Point of No Return", "The Turning Point",
        "Inside The Crisis", "Hidden Revelations", "The Investigation", "Unanswered Questions",
        "Fallout & Cover-Up", "Declassified Legacy",
    ]
    chapters = []
    for i, slice_i in enumerate(buckets):
        allocation = budget["chapters"][i]
        ch_head = slice_i[0][0] if slice_i[0][0] != "Introduction" else arc_names[i % len(arc_names)]
        ch_title = _trim_words(ch_head, 36)
        raw_txt = " ".join(s for _, s in slice_i)
        words = raw_txt.split()
        if len(words) > allocation["word_maximum"]:
            raw_txt = " ".join(words[:allocation["word_maximum"]]).rsplit(".", 1)[0] + "."
        if i == 0:
            narr = f"{dossier['hook_hint']}. {raw_txt}"
        elif i == n_ch - 1:
            narr = raw_txt
        else:
            narr = f"{raw_txt}"
        narr_words = narr.split()
        if len(narr_words) > allocation["word_maximum"]:
            narr = " ".join(narr_words[:allocation["word_maximum"]]).rsplit(".", 1)[0] + "."

        num_m = re.search(r"(\$[\d,]+(?:\s*(?:million|billion))?|\b\d{1,3}(?:,\d{3})+\b|\b\d+\s*(?:miles|feet|hours|days|years|men|bombs|minutes)\b)", raw_txt, re.I)
        stat_b = num_m.group(1).upper()[:18] if num_m else str(dossier["year"])
        chapters.append({
            "chapter_title": ch_title,
            "hook_top": _trim_words(ch_title, 22).upper(),
            "hook_sub": f"CHAPTER {i+1:02d} • {dossier['year']} • {dossier['location'][:16]}",
            "newspaper_headline": _trim_words(f"{ch_title}: {dossier['wiki_title']}", 42).upper(),
            "narration": narr,
            "polaroid_caption": f"CHAPTER {i+1:02d} • {dossier['wiki_title'][:26].upper()}",
            "stamp_line1": "DECLASSIFIED" if i % 2 == 0 else "TOP SECRET",
            "stamp_line2": f"CHAPTER {i+1:02d} • {dossier['year']}",
            "forensic_header": f"DOSSIER PART {i+1:02d} • {ch_title[:20].upper()}",
            "forensic_lines": [
                f"CHAPTER {i+1:02d}: {ch_title[:30].upper()}",
                f"LOCATION: {dossier['location'][:30]}",
                f"FACT: {_trim_words(slice_i[0][1], 40).upper()}",
            ],
            "split_left_label": f"ARCHIVE FILE {i+1}A",
            "split_right_label": f"EVIDENCE {i+1}B",
            "climax_stat_label": f"CHAPTER {i+1:02d} • {dossier['year']}",
            "climax_stat_big": stat_b,
            "climax_stat_sub": f"SECTOR: {dossier['location'][:26]}",
        })

    chapters = _dedupe_chapter_titles_v20(chapters)
    wt = dossier["wiki_title"].upper().split()
    raw_doc_t = f"{dossier['hook_hint']} ({dossier['year']} Full Documentary)"
    if len(raw_doc_t) > 92:
        raw_doc_t = f"{dossier['hook_hint']} ({dossier['year']})"
    return {
        "video_title": _clean_doc_title_v20(raw_doc_t, year=dossier["year"], max_c=92),
        "thumb_white": _trim_words(" ".join(wt[:-1]) if len(wt) > 1 else "THE SECRET OF", 18).upper(),
        "thumb_red": _trim_words(wt[-1] if wt else str(dossier["year"]), 14).upper(),
        "thumb_stamp": "CIA ARCHIVE" if dossier["mode"] == "behind_the_curtain" else "HISTORY UNSEALED",
        "thumb_pill": str(dossier["year"]),
        "thumb_teaser": "THE DECLASSIFIED ARCHIVAL FILE" if dossier["mode"] == "behind_the_curtain" else "FULL ARCHIVAL DOCUMENTARY",
        "video_queries_broll": [],
        "tags": ["history documentary", "full documentary", "us history", "cold war", "declassified", dossier["wiki_title"].lower(), str(dossier["year"])],
        "chapters": chapters,
    }


def build_longform_script_v20(dossier):
    budget = dossier.get("runtime_budget") or build_runtime_budget(dossier.get("sections") or [])
    n_ch = budget["chapter_count"]
    fb = _fallback_adaptive_script_v20(dossier)
    if not (os.environ.get("GROQ_API_KEY", "").strip() or os.environ.get("GEMINI_API_KEY", "").strip()):
        fb["provider"] = "v41-deterministic-fallback"
        validate_script_word_budget(fb, budget)
        return fb

    sec_index = "\n".join(f"- {h}: {b[:220]}" for h, b in dossier["sections"][:18])
    _v41_dir = dossier.get("v41_directive", "V41 NAPOLEON 16:9: archive-first, factual, cinematic, English, no V2 treatment.")
    outline_prompt = (
        f"{_v41_dir}\n"
        f"CHANNEL: {dossier['channel_name']}\n"
        f"SUBJECT: {dossier['wiki_title']} ({dossier['year']})\n"
        f"LOCATION: {dossier['location']}\n"
        f"HOOK ANGLE: {dossier['hook_hint']}\n"
        f"EXACT CHAPTER COUNT REQUIRED: {n_ch}\n\n"
        f"VERIFIED WIKIPEDIA SECTION MAP:\n{sec_index}"
    )
    bp, prov = _call_llm_json_v20(OUTLINE_SYSTEM_PROMPT_V20, outline_prompt, timeout=50)
    if not bp or not isinstance(bp.get("outline"), list) or len(bp["outline"]) < max(3, n_ch - 2):
        fb["provider"] = "v41-deterministic-fallback"
        validate_script_word_budget(fb, budget)
        return fb

    outline = bp["outline"][:n_ch]
    while len(outline) < n_ch:
        outline.append({"chapter_title": fb["chapters"][len(outline)]["chapter_title"], "focus": "Verified turning point and aftermath."})

    buckets = _slice_dossier_into_buckets(dossier, n_ch)
    final_chapters = []
    prev_closing = ""
    for i in range(n_ch):
        slice_txt = " ".join(f"[{h}] {s}" for h, s in buckets[i])[:4200]
        ch_plan = outline[i]
        allocation = budget["chapters"][i]
        ch_prompt = (
            f"{_v41_dir}\n"
            f"DOCUMENTARY TITLE: {bp.get('video_title', fb['video_title'])}\n"
            f"CHANNEL: {dossier['channel_name']} | SUBJECT: {dossier['wiki_title']} ({dossier['year']})\n"
            f"CHAPTER {i+1} OF {n_ch}: {ch_plan.get('chapter_title', fb['chapters'][i]['chapter_title'])}\n"
            f"TARGET CHAPTER RUNTIME: {allocation['target_seconds']:.3f} seconds\n"
            f"SPOKEN WORD BUDGET: {allocation['word_minimum']}–{allocation['word_maximum']} words; target {allocation['word_target']}\n"
            f"ANGLE: {ch_plan.get('focus', '')}\n"
            f"{'OPENING CHAPTER: Start immediately with an unforgettable cold-open hook!' if i == 0 else ''}"
            f"{'FINAL CHAPTER: Deliver an unforgettable, self-contained conclusion.' if i == n_ch - 1 else 'End with a smooth investigative hook into the next chapter.'}\n"
            f"{('PREVIOUS CHAPTER ENDED WITH: ' + prev_closing) if prev_closing else ''}\n\n"
            f"VERIFIED ARCHIVAL FACTS FOR THIS CHAPTER:\n{slice_txt}"
        )
        ch_res, ch_prov = _call_llm_json_v20(CHAPTER_SYSTEM_PROMPT_V20, ch_prompt, timeout=50)
        fb_ch = fb["chapters"][i]

        def _inside_word_budget(candidate):
            if not isinstance(candidate, dict):
                return False
            count = len(str(candidate.get("narration") or "").split())
            return allocation["word_minimum"] <= count <= allocation["word_maximum"]

        if not _inside_word_budget(ch_res):
            previous_count = len(str((ch_res or {}).get("narration") or "").split())
            retry_prompt = ch_prompt + (
                f"\nCRITICAL RUNTIME REVISION: the previous draft had {previous_count} words. "
                f"Return a complete replacement with {allocation['word_minimum']}–{allocation['word_maximum']} words. "
                "Do not acknowledge the instruction and do not return commentary."
            )
            retry_res, retry_prov = _call_llm_json_v20(CHAPTER_SYSTEM_PROMPT_V20, retry_prompt, timeout=50)
            if _inside_word_budget(retry_res):
                ch_res, ch_prov = retry_res, retry_prov or ch_prov
        if _inside_word_budget(ch_res):
            for ck, cv in fb_ch.items():
                if not ch_res.get(ck):
                    ch_res[ck] = cv
            ch_res["narration"] = re.sub(r"[\[\]\*#_`]", "", str(ch_res["narration"])).strip()
            ch_res["chapter_title"] = _trim_words(ch_res["chapter_title"], 40)
            final_chapters.append(ch_res)
            prov = ch_prov or prov
        else:
            final_chapters.append(fb_ch)
        prev_closing = final_chapters[-1]["narration"][-220:]
        time.sleep(0.9)

    final_chapters = _dedupe_chapter_titles_v20(final_chapters)
    res = {
        "video_title": _clean_doc_title_v20(bp.get("video_title") or fb["video_title"], year=dossier["year"], max_c=92),
        "thumb_white": _trim_words(bp.get("thumb_white") or fb["thumb_white"], 18).upper(),
        "thumb_red": _trim_words(bp.get("thumb_red") or fb["thumb_red"], 14).upper(),
        "thumb_stamp": _trim_words(bp.get("thumb_stamp") or fb["thumb_stamp"], 16).upper(),
        "thumb_pill": _trim_words(bp.get("thumb_pill") or fb["thumb_pill"], 15).upper(),
        "thumb_teaser": _trim_words(bp.get("thumb_teaser") or fb["thumb_teaser"], 36).upper(),
        "video_queries_broll": bp.get("video_queries_broll") or [],
        "tags": bp.get("tags") or fb["tags"],
        "chapters": final_chapters,
        "provider": prov or "v41-hybrid",
    }
    # Propagate viral miniature headline & teaser onto Chapter 1 so Frame-0 Cold Open matches the miniature!
    if res["chapters"]:
        res["chapters"][0]["thumb_white"] = res["thumb_white"]
        res["chapters"][0]["thumb_red"] = res["thumb_red"]
        res["chapters"][0]["thumb_pill"] = res["thumb_pill"]
        res["chapters"][0]["hook_teaser"] = res["chapters"][0].get("hook_teaser") or res["thumb_teaser"]
    tot_w = sum(len(c["narration"].split()) for c in res["chapters"])
    validate_script_word_budget(res, budget)
    print(f"[V41 NAPOLEON 16:9 LONGFORM SCRIPT OK via {res['provider']}] '{res['video_title']}' | {n_ch} chapters | {tot_w} words | target {budget['target_seconds'] / 60:.2f} min")
    return res


def fmt_ts(sec):
    return f"{int(sec // 60):02d}:{int(sec % 60):02d}"


def _render_chapter_v20_job(job):
    """Parallel multi-core V41 NAPOLEON 16:9 Chapter Worker (real moving videos + Johnny Harris dossiers!)."""
    idx, total_ch, ch, ch_ev, ch_videos, cfg, cdir = job
    os.makedirs(cdir, exist_ok=True)
    is_final = (idx == total_ch - 1)
    # Reference-matching long-form has no promotional banner or midroll.
    show_banner = False

    voice_mp3 = os.path.join(cdir, "voice.mp3")
    audio_m4a = os.path.join(cdir, "audio.m4a")
    ch_mp4 = os.path.join(cdir, f"ch{idx+1:02d}_v41_1080p.mp4")

    v_dur, words = synthesize_voice_v15(
        ch["narration"], voice_mp3,
        voice=cfg["voice"], rate=cfg.get("voice_rate", "+2%"), pitch=cfg.get("voice_pitch", "-2Hz"),
    )
    # Conform measured narration to this chapter's exact frame allocation.
    # Only ±6% pitch-preserving adjustment is safe; larger mismatches require a
    # script rewrite instead of silently producing an over-length episode.
    speech_off = 2.0
    outro_len = 4.2 if is_final else 0.0
    nonvoice_seconds = speech_off + (outro_len + 0.35 if is_final else 1.2)
    target_chapter_seconds = float(ch.get("target_seconds") or 0.0)
    target_voice_seconds = target_chapter_seconds - nonvoice_seconds
    if target_voice_seconds < 30.0:
        raise RuntimeBudgetError(f"Chapter {idx + 1} is missing a valid runtime allocation")
    original_voice_mp3 = voice_mp3
    tempo = v_dur / target_voice_seconds
    require_safe_tempo(tempo, f"chapter {idx + 1} narration")
    conformed_voice_wav = os.path.join(cdir, "voice_conformed.wav")
    conformed_v_dur = conform_audio_to_wav(FFMPEG, voice_mp3, conformed_voice_wav, tempo)
    time_scale = conformed_v_dur / v_dur
    scaled_words = []
    for word in words:
        scaled = dict(word)
        for key in ("s", "e", "t0", "t1", "start", "end"):
            if key in scaled and scaled[key] is not None:
                scaled[key] = float(scaled[key]) * time_scale
        scaled_words.append(scaled)
    words = scaled_words
    voice_mp3 = conformed_voice_wav
    v_dur = conformed_v_dur
    raw_d = speech_off + v_dur + (outro_len + 0.35 if is_final else 1.2)
    tot_d = round(round(raw_d * 24) / 24.0, 4)
    if abs(tot_d - target_chapter_seconds) > (1 / 24 + 0.02):
        raise RuntimeBudgetError(
            f"Chapter {idx + 1} measured {tot_d:.4f}s; allocated {target_chapter_seconds:.4f}s"
        )
    conformance = {
        "chapter": idx + 1,
        "target_seconds": target_chapter_seconds,
        "raw_voice_seconds": round(v_dur / time_scale, 6),
        "conformed_voice_seconds": round(v_dur, 6),
        "tempo_ratio": round(tempo, 6),
        "chapter_seconds": tot_d,
    }
    # Build the picture edit from actual word timestamps before rendering. Each
    # beat carries its own query, sourced media and editorial layout.
    scene_plan = prepare_visual_beats(
        ch_ev, ch, words, v_dur, tot_d, speech_off, ch_videos,
        work_dir=os.path.join(cdir, "visual_beats"),
    )
    # Premium long-form sound is restrained: no radar/laser/whip/ticking template.
    sfx_plan = [(0.24, "braaam", 0.105, 0.50)]
    if is_final:
        sfx_plan.append((tot_d - outro_len - 0.2, "drop", 0.10, 0.50))

    env30, spec30 = mix_cinema_audio_v15(
        voice_mp3, tot_d, speech_off, audio_m4a,
        seed=ch_ev["year"] + idx * 19, sfx_plan=sfx_plan,
        sound_profile="napoleon_premium",
    )
    actual_d = render_v41_napoleon_longform_chapter(
        ch_ev, ch, v_dur, words, audio_m4a, ch_mp4,
        video_clips=ch_videos, show_outro=is_final, show_midroll_ad=show_banner,
        qa_out=os.path.join(cdir, "v41_napoleon_16x9_qa.jpg"), speech_off=speech_off,
        scene_plan=scene_plan,
    )
    if abs(actual_d - target_chapter_seconds) > (1 / 24 + 0.02):
        raise RuntimeBudgetError(f"Rendered chapter {idx + 1} drifted from its allocated runtime")
    for tmpf in (original_voice_mp3, voice_mp3, audio_m4a):
        try:
            if os.path.exists(tmpf):
                os.remove(tmpf)
        except Exception:
            pass
    gc.collect()
    return idx, ch_mp4, actual_d, ch["chapter_title"], scene_plan, conformance


def main():
    cfg = json.load(open("channel_config.json"))
    if str(cfg.get("mode")) != "behind_the_curtain" or "behind the curtain" not in str(cfg.get("channel_name", "")).lower():
        raise RuntimeError("V41 NAPOLEON 16:9 is locked to Behind The Curtain only")
    ap = argparse.ArgumentParser()
    ap.add_argument("--topic", default="", help="Optional specific topic override")
    ap.add_argument("--chapters", type=int, default=0, help="0 = automatic; forced count must fit the 60–105 s chapter policy")
    ap.add_argument("--target-minutes", type=float, default=0, help="Exact target runtime, 10–60; 0 = derive from dossier depth")
    ap.add_argument("--workers", type=int, default=0, help="0 = auto parallel workers")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--work-dir", default="/tmp/v41_napoleon_longform_work")
    args = ap.parse_args()

    dry = args.dry_run or (os.environ.get("DRY_RUN", "false").lower() == "true")
    forced_ch = args.chapters or int(os.environ.get("TARGET_CHAPTERS", "0") or "0")
    requested_minutes = args.target_minutes or float(os.environ.get("TARGET_MINUTES", "0") or "0")
    target_seconds = requested_minutes * 60 if requested_minutes else None
    workers = args.workers if args.workers > 0 else min(3, max(1, (os.cpu_count() or 2) - 1))
    os.makedirs(args.work_dir, exist_ok=True)
    print(f"=== {cfg['channel_name']} [V41 NAPOLEON PREMIUM 16:9 • 10-60 MIN] (workers={workers}, dry_run={dry}) ===")
    os.makedirs("state", exist_ok=True)
    json.dump({
        "system": "V41", "format": "NAPOLEON PREMIUM 16:9", "channel": cfg["channel_name"],
        "art_direction": "contemporary_editorial_archive",
        "thumbnail_style": "unique_ai_cinematic_key_art",
        "ai_thumbnail_required": True,
        "inside_video_ai_reconstruction": False,
        "production_budget_minutes": 60,
        "quality_priority": True,
        "video_encoding": {"preset": "fast", "crf": 17},
        "visual_timing": "sentence-aware 10–15 second narration beats",
        "duration_policy_minutes": [10, 60], "chapter_policy_seconds": [60, 105], "publication": "YouTube only",
        "requested_target_minutes": requested_minutes or "adaptive",
        "target_time": "20:00 America/New_York", "dry_run": dry,
        "built_at_utc": datetime.now(timezone.utc).isoformat(),
    }, open("state/v41_longform_build_manifest.json", "w"), indent=2)
    # Same-day UTC dedupe guard on scheduled runs (prevents cron-job.org + GitHub schedule double-upload!)
    today_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if (not dry) and (not (args.topic or "").strip()) and os.environ.get("GITHUB_EVENT_NAME") == "schedule":
        try:
            _hist = json.load(open("state/longform_log.json")) if os.path.exists("state/longform_log.json") else []
            if any(str(x.get("date", "")).startswith(today_utc) for x in _hist):
                print(f"[DAILY GUARD] Already published a Long-Form documentary today ({today_utc}) -> skipping duplicate cleanly.")
                return
        except Exception:
            pass
    topic_override_eff = args.topic or None
    dossier = scout_deep_documentary_v20(
        cfg, topic_override=topic_override_eff, forced_chapters=forced_ch,
        work_dir=args.work_dir, target_seconds=target_seconds,
    )
    runtime_budget = dossier["runtime_budget"]
    dossier["v41_directive"] = (
        "V41 NAPOLEON PREMIUM 16:9 — narration-led sourced visuals; factual, restrained English "
        "storytelling; contemporary editorial typography; quiet captions; exact media provenance; "
        "no generic stock slideshow and no V2 template treatment."
    )
    dossier["v41_archive_first"] = True
    doc_script = build_longform_script_v20(dossier)

    # V41 ARCHIVE-FIRST: many distinct exact-event cuts; stock atmosphere is a strictly capped fallback.
    vdir = os.path.join(args.work_dir, "real_videos_16x9")
    v41_clip_target = min(48, max(28, dossier["target_chapters"] * 2))
    discovered_videos = scout_real_videos_v20(
        dossier, doc_script, vdir, vertical=False,
        target_clips=v41_clip_target, dur_sec=11.5,
    )
    real_videos = [
        item for item in (discovered_videos or [])
        if isinstance(item, dict) and item.get("is_archival") and item.get("exact_story")
    ]
    print(f"[V41 ARCHIVE GATE] accepted={len(real_videos)} exact archival clips; rejected={len(discovered_videos or [])-len(real_videos)} context/stock clips", flush=True)
    write_v41_source_ledger(real_videos, "state/v41_longform_source_ledger_last.json", dossier)

    all_imgs = dossier["images"]
    n_imgs = len(all_imgs)
    total_ch = len(doc_script["chapters"])

    # NAPOLEON rule: no generated scenes inside the documentary. If exact moving
    # archive is sparse, the V41 renderer uses the verified archival photographs.
    _v41_ch_pool = []
    if real_videos:
        print(f"[V41 NAPOLEON ARCHIVE] {len(real_videos)} exact moving archive clips accepted.", flush=True)
    else:
        print("[V41 NAPOLEON ARCHIVE] No exact moving archive accepted; using verified archival stills only.", flush=True)
    jobs = []
    for idx, ch in enumerate(doc_script["chapters"]):
        cdir = os.path.join(args.work_dir, f"ch_{idx+1:02d}")
        start_image = idx * 2
        ch_imgs = all_imgs[start_image:start_image + 4]
        if len(ch_imgs) < 4:
            ch_imgs = all_imgs[-4:]
        if len(ch_imgs) < 4:
            raise RuntimeError(f"Chapter {idx + 1} does not have four sourced image candidates")
        ch_ev = dict(dossier)
        if _v41_ch_pool:
            _n_p = len(_v41_ch_pool)
            ch_ev["v41_ai_scenes"] = [_v41_ch_pool[(idx + k) % _n_p] for k in range(min(3, _n_p))]
        ch_ev["images"] = ch_imgs
        ch_ev["chapter_index"] = idx
        ch_ev["chapter_count"] = total_ch
        ch_ev["display_date"] = f"CH {idx+1:02d} • {ch['chapter_title'][:22].upper()}"
        # Rotate real verified videos across chapters so every chapter stays fresh!
        if real_videos:
            # Eight distinct moving archive plates per chapter: enough coverage to avoid a repeating four-clip loop.
            ch_vids = [real_videos[(idx * 5 + k) % len(real_videos)] for k in range(min(8, len(real_videos)))]
        else:
            ch_vids = []
        jobs.append((idx, total_ch, ch, ch_ev, ch_vids, cfg, cdir))

    results = {}
    if workers > 1 and total_ch > 1:
        print(f"[V41 PARALLEL RENDER] Dispatching {total_ch} chapters across {workers} CPU workers...")
        with ProcessPoolExecutor(max_workers=workers) as ex:
            futs = [ex.submit(_render_chapter_v20_job, j) for j in jobs]
            for fut in as_completed(futs):
                idx, ch_mp4, actual_d, ch_title, scene_plan, conformance = fut.result()
                results[idx] = (ch_mp4, actual_d, ch_title, scene_plan, conformance)
                print(f"  [CHAPTER DONE] {idx+1:02d}/{total_ch:02d} '{ch_title}' -> {actual_d:.1f}s")
    else:
        for j in jobs:
            idx, ch_mp4, actual_d, ch_title, scene_plan, conformance = _render_chapter_v20_job(j)
            results[idx] = (ch_mp4, actual_d, ch_title, scene_plan, conformance)
            print(f"  [CHAPTER DONE] {idx+1:02d}/{total_ch:02d} '{ch_title}' -> {actual_d:.1f}s")

    all_visual_assets = list(real_videos)
    visual_beat_count = 0
    source_film_beat_count = 0
    for _chapter_path, _chapter_dur, _chapter_title, plan, _conformance in results.values():
        visual_beat_count += len(plan)
        source_film_beat_count += sum(1 for beat in plan if (beat.get("primary") or {}).get("media_type") == "video")
        for beat in plan:
            for media_key in ("primary", "secondary"):
                media = beat.get(media_key)
                if not isinstance(media, dict) or not media.get("path"):
                    continue
                asset = dict(media)
                asset.update({
                    "layout": beat.get("layout"),
                    "query": beat.get("queries", [""])[0],
                    "beat_start": round(float(beat.get("start", 0.0)), 3),
                    "beat_end": round(float(beat.get("end", 0.0)), 3),
                })
                all_visual_assets.append(asset)
    write_v41_source_ledger(all_visual_assets, "state/v41_longform_source_ledger_last.json", dossier)

    # V41 NAPOLEON 16:9 opens directly on authentic archive at frame zero.
    chapter_mp4s, chapter_lines, srt_segments = [], [], []
    cursor_t = 0.0

    # 🔥 ASSEMBLE MASTER MP4 + EXACT CLICKABLE YOUTUBE TIMELINE CHAPTERS (00:00 FORMAT!)
    for idx in range(total_ch):
        ch_mp4, actual_d, ch_title, _scene_plan, _conformance = results[idx]
        chapter_mp4s.append(ch_mp4)
        chapter_lines.append(f"{fmt_ts(cursor_t)} {ch_title}")
        srt_segments.append((cursor_t, cursor_t + actual_d, doc_script["chapters"][idx].get("narration", ch_title)))
        cursor_t += actual_d

    target_master_seconds = float(runtime_budget["target_seconds"])
    if abs(cursor_t - target_master_seconds) > 0.15:
        raise RuntimeBudgetError(
            f"Planned master runtime {cursor_t:.3f}s differs from target {target_master_seconds:.3f}s"
        )
    json.dump({
        "system": "V41",
        "format": "NAPOLEON 16:9",
        "channel": "Behind The Curtain",
        "subject": dossier.get("wiki_title"),
        "duration_seconds": round(cursor_t, 3),
        "target_duration_seconds": target_master_seconds,
        "duration_policy_minutes": [10, 60],
        "runtime_budget": runtime_budget,
        "chapter_runtime_conformance": [results[index][4] for index in sorted(results)],
        "chapters": total_ch,
        "resolution": "1920x1080",
        "fps": 24,
        "archive_first": True,
        "art_direction": "NAPOLEON_PREMIUM_EDITORIAL",
        "narration_driven_visuals": True,
        "visual_beats": visual_beat_count,
        "source_film_beats": source_film_beat_count,
        "source_film_target_ratio": 0.30,
        "visual_beat_policy_seconds": [10, 15],
        "dynamic_commons_visuals_enabled": os.environ.get("V41_NAPOLEON_DYNAMIC_MEDIA", "1").lower() not in {"0", "false", "off"},
        "synchronized_english_captions": True,
        "sound_profile": "napoleon_premium",
        "thumbnail_style": "unique_ai_cinematic_key_art",
        "ai_thumbnail_required": True,
        "inside_video_ai_reconstruction": False,
        "v2_treatment_used": False,
        "book_midroll": False,
        "qa": "pending_master_probe",
    }, open("state/v41_longform_qa_last.json", "w"), indent=2)

    concat_txt = os.path.join(args.work_dir, "concat.txt")
    with open(concat_txt, "w") as f:
        for p in chapter_mp4s:
            f.write(f"file '{os.path.abspath(p)}'\n")
    master_mp4 = os.path.join(args.work_dir, "v41_napoleon_16x9_master_1080p.mp4")
    # Stream-copy video (fast, lossless) + re-mux ONE seamless PTS-locked AAC audio stream (ZERO cumulative sync drift!)
    subprocess.run([
        FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", concat_txt,
        "-c:v", "copy",
        "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2",
        "-af", "aresample=async=1:first_pts=0,loudnorm=I=-15.7:TP=-2.3:LRA=5",
        "-movflags", "+faststart", master_mp4,
    ], check=True)
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise RuntimeError("FFprobe is required to verify the actual master runtime before publication")
    master_duration = float(subprocess.check_output([
        ffprobe, "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", master_mp4,
    ], text=True).strip())
    if abs(master_duration - target_master_seconds) > 0.25:
        raise RuntimeBudgetError(
            f"Muxed master is {master_duration:.3f}s; target is {target_master_seconds:.3f}s. Publication blocked."
        )
    qa_path = "state/v41_longform_qa_last.json"
    qa_report = json.load(open(qa_path))
    qa_report.update({
        "qa": "pass",
        "duration_seconds": round(master_duration, 3),
        "planned_duration_seconds": round(cursor_t, 3),
        "master_runtime_error_seconds": round(master_duration - target_master_seconds, 6),
        "master_probe_verified": True,
    })
    json.dump(qa_report, open(qa_path, "w"), indent=2)
    cursor_t = master_duration

    # UNIQUE AI CINEMATIC KEY ART is required for every NAPOLEON episode.
    # AI belongs to YouTube packaging only: the documentary picture edit remains
    # archive-led. No stock/photo fallback and no previous-episode cover is allowed.
    thumb_jpg = os.path.join(args.work_dir, "v41_napoleon_16x9_thumb_1280x720.jpg")
    thumbnail_receipt = generate_napoleon_ai_thumbnail(
        dossier["id"], doc_script["video_title"], cfg["channel_name"],
        doc_script["thumb_white"], doc_script["thumb_red"], thumb_jpg,
        location=dossier.get("location", ""), year=dossier.get("year", ""),
    )
    print(f"[NAPOLEON AI THUMBNAIL READY] {thumbnail_receipt['thumbnail_path']}", flush=True)

    miniature_hasher = hashlib.sha256()
    with open(thumb_jpg, "rb") as miniature_file:
        for miniature_chunk in iter(lambda: miniature_file.read(1024 * 1024), b""):
            miniature_hasher.update(miniature_chunk)
    longform_miniature_sha256 = miniature_hasher.hexdigest()
    longform_history_path = "state/longform_log.json"
    longform_history = json.load(open(longform_history_path)) if os.path.exists(longform_history_path) else []
    reused_miniature = next(
        (row for row in longform_history if row.get("miniature_sha256") == longform_miniature_sha256),
        None,
    )
    if reused_miniature:
        raise RuntimeError(
            f"[MINIATURE UNIQUENESS] BTC long-form cover was already used by {reused_miniature.get('id')}"
        )
    print(f"[BTC LONGFORM MINIATURE UNIQUE] sha256={longform_miniature_sha256[:16]}…", flush=True)
    _raw_yt_t = doc_script["video_title"].strip()
    yt_title = (_raw_yt_t[:76].rsplit(" ", 1)[0].rstrip(":,-— ") if len(_raw_yt_t) > 76 else _raw_yt_t)
    yt_title = re.sub(r"\s+(?:that|the|a|an|of|in|to|for|with|and|or|on|at|by|from|into)$", "", yt_title, flags=re.I).rstrip(":,-— ")
    source_urls = list(dossier.get("sources") or [])
    for asset in all_visual_assets:
        source_urls.append(asset.get("description_url") or asset.get("source_url") or asset.get("url") or "")
    source_urls = list(dict.fromkeys(str(url).strip() for url in source_urls if str(url).strip()))
    sources_txt = "\n".join(source_urls[:18])
    if len(source_urls) > 18:
        sources_txt += f"\n… and {len(source_urls) - 18} additional timestamped visual sources in the production ledger."
    yt_desc = (
        f"{cfg['description_footer']}\n\n"
        f"---\n"
        f"{yt_title}\n\n"
        f"{dossier['summary']}\n\n"
        f"CHAPTERS:\n" + "\n".join(chapter_lines) + "\n\n"
        f"Verified Archival Sources:\n{sources_txt}\n"
        f"Map cartography © Esri World Imagery Satellite.\n\n"
        f"{cfg.get('weekly_hashtags', '#HistoryDocumentary #ColdWar #USHistory #Declassified')} #{dossier['year']}"
    )

    if not dry:
        publish_at = next_20_eastern()
        print(f"[V41 FIXED US PEAK] Native YouTube publishAt={publish_at.isoformat()} (20:00 America/New_York)", flush=True)
        upload_result = upload_documentary(
            master_mp4, yt_title, yt_desc, doc_script["tags"],
            thumbnail_path=thumb_jpg, publish_at=publish_at,
        )
        vid_id = upload_result["video_id"]
        pub_at_iso = upload_result["publish_at_utc"]
        print("[V41 PLATFORM POLICY] Long-form publishes to Behind The Curtain YouTube only.", flush=True)
        os.makedirs("state", exist_ok=True)
        lf_p = "state/longform_log.json"
        hist = json.load(open(lf_p)) if os.path.exists(lf_p) else []
        hist.append({
            "id": dossier["id"], "date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            "system": "V41", "format": "NAPOLEON 16:9",
            "title": yt_title, "chapters": total_ch, "duration": fmt_ts(cursor_t),
            "video_id": vid_id, "publish_at_utc": pub_at_iso,
            "target_time": "20:00 America/New_York",
            "miniature_sha256": longform_miniature_sha256,
            "miniature_keyart_sha256": thumbnail_receipt["keyart_sha256"],
            "miniature_ai_generated": True,
            "miniature_unique": True,
        })
        json.dump(hist[-3000:], open(lf_p, "w"), indent=2)

        print(f"[V41 LONGFORM READY] https://www.youtube.com/watch?v={vid_id} | publishAt={pub_at_iso}", flush=True)
    else:
        print(f"[V41 NAPOLEON 16:9 LONGFORM DRY RUN OK] {master_mp4} ({fmt_ts(cursor_t)}, {total_ch} chapters) | Thumb: {thumb_jpg}")
        print("YOUTUBE CHAPTERS:\n" + "\n".join(chapter_lines))


if __name__ == "__main__":
    main()

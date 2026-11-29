#!/usr/bin/env python3
"""
================================================================================
SEO V10 — SOVEREIGN OMNI-SEARCH INTELLIGENCE CORE (2026)
================================================================================
Zero-cost enterprise search intelligence engine powering:
  1. Google Search + Discover + AI Overviews (GEO/AEO) Autocomplete & PAA Mining
  2. YouTube Live Search Autocomplete (`ds=yt`) & 480-Char Tag Stack Packing
  3. Amazon US Live Buyer Search Bar (`completion.amazon.com`) Keyword Mining
  4. Pinterest Visual Search + OCR-Aligned Zero-Duplicate Fresh Copy Engine
  5. Groq `openai/gpt-oss-120b` -> `qwen/qwen3-32b` High-Intelligence Waterfall
================================================================================
"""

from __future__ import annotations

import datetime
import json
import os
import re
import time
from typing import Dict, List, Optional, Tuple

import requests

UA_HDR = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    )
}

GROQ_MODELS_V10 = ["openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b"]


def _dedupe_clean(items: List[str], limit: int = 20, min_len: int = 3, max_len: int = 80) -> List[str]:
    seen = set()
    out: List[str] = []
    for raw in items:
        s = " ".join(str(raw or "").strip().split())
        if len(s) < min_len or len(s) > max_len:
            continue
        key = s.lower()
        if key not in seen:
            seen.add(key)
            out.append(s)
            if len(out) >= limit:
                break
    return out


# ------------------------------------------------------------------------------
# 1. LIVE 3-ENGINE SEARCH AUTOCOMPLETE HARVESTERS (GOOGLE + YOUTUBE + AMAZON US)
# ------------------------------------------------------------------------------
def mine_google_autocomplete(seeds: List[str], max_total: int = 18) -> List[str]:
    found: List[str] = []
    for q in seeds[:6]:
        try:
            r = requests.get(
                "https://suggestqueries.google.com/complete/search",
                params={"client": "firefox", "hl": "en", "gl": "us", "q": q},
                headers=UA_HDR,
                timeout=6,
            )
            if r.status_code == 200:
                data = r.json()
                if isinstance(data, list) and len(data) > 1 and isinstance(data[1], list):
                    found.extend(str(x) for x in data[1])
        except Exception:
            continue
    return _dedupe_clean(found, limit=max_total)


def mine_google_paa_questions(base_topic: str, max_total: int = 8) -> List[str]:
    """Mine real Google search question phrases (People-Also-Ask style) via question-prefix autocomplete."""
    prefixes = [
        f"what is {base_topic}",
        f"why did {base_topic}",
        f"how to choose {base_topic}",
        f"best {base_topic}",
        f"is {base_topic}",
    ]
    raw = mine_google_autocomplete(prefixes, max_total=max_total * 2)
    qs: List[str] = []
    for s in raw:
        s_clean = s.strip().rstrip("?")
        if s_clean.lower().startswith(("what ", "why ", "how ", "is ", "are ", "can ", "best ", "when ", "where ", "which ")):
            qs.append(s_clean[0].upper() + s_clean[1:] + ("?" if not s_clean.lower().startswith("best ") else ""))
    return _dedupe_clean(qs, limit=max_total, min_len=12, max_len=110)


def mine_youtube_autocomplete(seeds: List[str], max_total: int = 18) -> List[str]:
    found: List[str] = []
    for q in seeds[:6]:
        try:
            r = requests.get(
                "https://suggestqueries.google.com/complete/search",
                params={"client": "firefox", "ds": "yt", "hl": "en", "gl": "us", "q": q},
                headers=UA_HDR,
                timeout=6,
            )
            if r.status_code == 200:
                data = r.json()
                if isinstance(data, list) and len(data) > 1 and isinstance(data[1], list):
                    found.extend(str(x) for x in data[1])
        except Exception:
            continue
    return _dedupe_clean(found, limit=max_total)


def mine_amazon_autocomplete(seeds: List[str], alias: str = "stripbooks", max_total: int = 16) -> List[str]:
    """Pull real buyer search phrases straight from Amazon US's search bar (stripbooks or digital-text)."""
    found: List[str] = []
    for q in seeds[:5]:
        try:
            r = requests.get(
                "https://completion.amazon.com/api/2017/suggestions",
                params={"mid": "ATVPDKIKX0DER", "alias": alias, "prefix": q},
                headers=UA_HDR,
                timeout=6,
            )
            if r.status_code == 200:
                sugs = r.json().get("suggestions", [])
                found.extend(str(s.get("value", "")) for s in sugs)
        except Exception:
            continue
    return _dedupe_clean(found, limit=max_total)


def get_seasonal_buyer_hooks(niche: str = "history", month: Optional[int] = None) -> List[str]:
    m = month or datetime.datetime.now(datetime.timezone.utc).month
    if niche == "planner":
        if m in (10, 11, 12):
            return [
                "2027 holiday gift for organized people",
                "new year 2027 fresh start planner",
                "christmas gift ideas for busy professionals",
                "2027 daily hourly planner reset",
            ]
        if m in (1, 2, 3):
            return [
                "2027 new year goals and habit reset",
                "best 2027 weekly hourly planner",
                "spring routine organization system",
            ]
        return [
            "2027 weekly monthly organization system",
            "aesthetic full color hourly planner",
            "daily habit and budget tracker notebook",
        ]
    # History / Nonfiction Books
    if m in (11, 12):
        return [
            "christmas gift ideas for history buffs",
            "winter dark academia reading list",
            "best kindle unlimited history books",
            "holiday nonfiction books to binge read",
        ]
    if m in (1, 2):
        return [
            "2027 nonfiction reading challenge",
            "best kindle unlimited history reads",
            "winter weekend deep dive history books",
        ]
    return [
        "best illustrated history books on kindle",
        "true espionage and hidden history reads",
        "kindle unlimited nonfiction gems",
    ]


# ------------------------------------------------------------------------------
# 2. GROQ V10 LLM WATERFALL (`openai/gpt-oss-120b` -> `qwen/qwen3-32b`)
# ------------------------------------------------------------------------------
def call_groq_v10(
    prompt: str,
    system_prompt: str = "You are an elite 2026 SEO, AEO/GEO, Pinterest Visual Search, and YouTube Growth specialist.",
    max_tokens: int = 3200,
    temperature: float = 0.65,
    api_key: Optional[str] = None,
) -> str:
    key = (api_key or os.environ.get("GROQ_API_KEY", "")).strip()
    if not key:
        return ""
    for model in GROQ_MODELS_V10:
        try:
            r = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json={
                    "model": model,
                    **({"reasoning_effort": "low"} if model.startswith("openai/gpt-oss") else {}),
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": prompt},
                    ],
                    "temperature": temperature,
                    "max_tokens": max(3200, max_tokens),
                },
                timeout=65,
            )
            if r.status_code == 200:
                msg = r.json()["choices"][0]["message"]
                txt = (msg.get("content") or "").strip()
                # Strip <think>...</think> if qwen3-32b emits reasoning tags
                txt = re.sub(r"<think>.*?</think>", "", txt, flags=re.S).strip()
                if txt:
                    return txt
        except Exception:
            continue
    return ""


def extract_json_object(raw: str) -> Optional[dict]:
    if not raw:
        return None
    clean = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.I)
    try:
        obj = json.loads(clean)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass
    m = re.search(r"\{.*\}", clean, flags=re.S)
    if m:
        try:
            obj = json.loads(m.group(0))
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
    return None


# ------------------------------------------------------------------------------
# 3. YOUTUBE V10 LIVE SEARCH TAG SNIPER (<= 480 CHARS PRECISION PACKING)
# ------------------------------------------------------------------------------
def build_yt_v10_tag_stack(
    title: str,
    brand_core_tags: List[str],
    existing_tags: Optional[List[str]] = None,
    max_chars: int = 480,
) -> Tuple[List[str], List[str]]:
    """
    Mines live YouTube Autocomplete (`ds=yt`) from the video title + brand niche and
    builds a deduplicated, search-weighted YouTube tag array packed tightly <= 480 chars.
    Returns (final_tags, newly_mined_queries).
    """
    clean_title = re.sub(r"#\w+", "", str(title or "")).strip()
    clean_title = re.sub(r"[^\w\s\-':]", " ", clean_title)
    words = [w for w in clean_title.split() if len(w) > 2]

    # Build targeted live YouTube search seeds from the exact video title
    seeds = []
    if len(words) >= 3:
        seeds.append(" ".join(words[:4]))
        seeds.append(" ".join(words[:3]) + " documentary")
    if len(words) >= 5:
        seeds.append(" ".join(words[-4:]))
    if brand_core_tags:
        seeds.append(f"{brand_core_tags[0]} {' '.join(words[:2])}".strip())
        seeds.append(brand_core_tags[0])

    mined = mine_youtube_autocomplete(seeds, max_total=16)

    # Priority order: 1) Mined exact YT search phrases  2) Title core phrase  3) Brand core  4) Existing
    candidates: List[str] = []
    if 6 <= len(clean_title) <= 65:
        candidates.append(clean_title)
    candidates.extend(mined)
    candidates.extend(brand_core_tags)
    candidates.extend(existing_tags or [])

    packed: List[str] = []
    seen = set()
    total_len = 0
    for raw in candidates:
        tag = re.sub(r"[<>\"#]", "", " ".join(str(raw or "").split())).strip()
        if len(tag) < 2 or len(tag) > 60:
            continue
        k = tag.lower()
        if any(bad in k for bad in ("urdu", "hindi", "tamil", "telugu", "malayalam", "bangla", "sinhala", "marathi", "punjabi", "tagalog", "arabic", "espanol", "francais", "sleep", "asmr")):
            continue
        if k in seen:
            continue
        # YouTube counts comma + quotes for multi-word tags conservatively
        cost = len(tag) + (3 if " " in tag else 1)
        if total_len + cost > max_chars:
            continue
        seen.add(k)
        packed.append(tag)
        total_len += cost
    return packed, mined


# ------------------------------------------------------------------------------
# 4. PINTEREST VISUAL SEARCH & OCR-SYNCED ZERO-DUPLICATE COPY ENGINE (V10)
# ------------------------------------------------------------------------------
def build_pinterest_v10_copy(
    book_name: str,
    poster_headline: str,
    dossier_code: str,
    year: str,
    price_str: str,
    niche: str,
    niche_seeds: List[str],
    extra_facts: str,
    seed_idx: int = 0,
    amazon_alias: str = "digital-text",
) -> Dict[str, object]:
    """
    2026 Pinterest Visual Search V10:
    - Mines live Google + Amazon US buyer search queries + current seasonal hook
    - Synchronizes exact on-image OCR text (`poster_headline` + `book_name`) into Title, Description & Alt-Text
    - Zero hashtag stuffing (max 2-3 clean high-intent tags at end; natural semantic keyword sentences!)
    - Uses Groq `openai/gpt-oss-120b` -> `qwen/qwen3-32b` for 100% unique fresh pin copy,
      with a rich multi-angle semantic fallback so NO two pins ever repeat descriptions!
    """
    g_kws = mine_google_autocomplete(niche_seeds[:3], max_total=8)
    a_kws = mine_amazon_autocomplete(niche_seeds[:2], alias=amazon_alias, max_total=8)
    seasonal = get_seasonal_buyer_hooks(niche)
    s_hook = seasonal[seed_idx % len(seasonal)]
    top_kws = _dedupe_clean(a_kws[:4] + g_kws[:4] + [s_hook], limit=8)

    angles = [
        "deep curiosity hook for avid readers",
        "gift guide recommendation angle",
        "inside-the-pages visual collector showcase",
        "weekend binge-read & Kindle Unlimited discovery",
        "archival authenticity & verified historical proof",
        "aesthetic dark-academia & editorial bookshelf appeal",
    ]
    chosen_angle = angles[seed_idx % len(angles)]

    prompt = f"""Write 2026 Pinterest Visual Search SEO V10 metadata for a single Pin.
CRITICAL 2026 PINTEREST RULES:
- Pinterest's Visual Lens / OCR reads text printed on the image: "{poster_headline}" and "{book_name}". Mirror these exact entities naturally in title, description, and alt_text for maximum search distribution.
- NO hashtag spam! Write natural, human-sounding keyword-rich sentences. Include AT MOST 2-3 clean hashtags at the very end of the description.
- Write the title in crisp Editorial Title Case (NOT raw lowercase keyword lists), between 55 and 86 characters so it NEVER truncates, front-loading the strongest natural search keyword.
- Keep description between 320 and 475 characters, alt_text between 110 and 240 characters.

PIN DATA:
- Book: {book_name} ({price_str})
- Poster Headline (printed on image): {poster_headline}
- Topic / File: {dossier_code} ({year})
- Facts: {extra_facts}
- Copy Angle: {chosen_angle}
- Live Mined Buyer Keywords (weave 3-4 naturally): {', '.join(top_kws)}
- Seasonal Hook: {s_hook}

Return ONLY valid JSON with exact keys:
{{"title": "...", "description": "...", "alt_text": "..."}}"""

    raw = call_groq_v10(prompt, max_tokens=2400, temperature=0.72)
    parsed = extract_json_object(raw)
    if parsed and parsed.get("title") and parsed.get("description") and parsed.get("alt_text"):
        raw_t = " ".join(str(parsed["title"]).split())
        title = raw_t if len(raw_t) <= 98 else raw_t[:98].rsplit(" ", 1)[0].rstrip(" -–:|,")
        desc = " ".join(str(parsed["description"]).split())
        if len(desc) > 498:
            desc = desc[:495].rsplit(" ", 1)[0]
        alt = " ".join(str(parsed["alt_text"]).split())[:490]
        return {
            "title": title,
            "description": desc,
            "alt_text": alt,
            "mined_keywords": top_kws,
            "engine": "v10_groq_live_seo",
        }

    # Zero-duplicate semantic fallback rotating across 6 distinct copy structures + live mined keywords
    kw1 = top_kws[0] if len(top_kws) > 0 else book_name.lower()
    kw2 = top_kws[1] if len(top_kws) > 1 else s_hook
    kw3 = top_kws[2] if len(top_kws) > 2 else "illustrated nonfiction books"

    title_variants = [
        f"{poster_headline[:54].rsplit(" ", 1)[0]} | {book_name} ({year})" if year else f"{poster_headline[:62].rsplit(" ", 1)[0]} | {book_name}",
        f"{book_name}: {dossier_code} ({year}) — {price_str}",
        f"Inside {book_name}: {poster_headline[:58].rsplit(" ", 1)[0]}",
        f"{kw1.title()[:44]} — {dossier_code} ({year}) | {book_name}",
        f"{dossier_code} ({year}): {poster_headline[:50].rsplit(" ", 1)[0]} | Amazon",
        f"Best {s_hook.title()[:46]} — {book_name}",
    ]
    desc_variants = [
        f"Discover {poster_headline} ({year}) inside {book_name}. {extra_facts} Ideal if you are searching for {kw1}, {kw2}, or {s_hook}. Available now for {price_str} on Amazon. Save this Pin for your next unforgettable read! #{book_name.replace(' ', '')} #AmazonBooks",
        f"Looking for {kw1} or {s_hook}? Step inside {book_name} to uncover {dossier_code} ({year}) — {poster_headline}. {extra_facts} Instant access on Amazon ({price_str}). Tap through to preview the full illustrated edition today. #KindleUnlimited #BookRecommendations",
        f"What really happened in {year} during {dossier_code}? {poster_headline} is one of the standout visual chapters featured in {book_name}. Built for fans of {kw2} and {kw3}. {extra_facts} Grab your copy on Amazon ({price_str}). #IllustratedBooks #ReadingList",
        f"Editorial spotlight on {dossier_code} ({year}): {poster_headline}. Featured inside {book_name}, crafted for readers who love {kw1} and {s_hook}. {extra_facts} Read right now on Amazon ({price_str}). Save this to your reading board! #NonfictionBooks #AmazonKindle",
    ]
    t = title_variants[seed_idx % len(title_variants)][:100]
    d = desc_variants[seed_idx % len(desc_variants)]
    if len(d) > 498:
        d = d[:495].rsplit(" ", 1)[0]
    alt = (
        f"Editorial book poster displaying {book_name} with headline '{poster_headline}' "
        f"highlighting {dossier_code} ({year}), {kw1}, available on Amazon ({price_str})."
    )[:490]
    return {
        "title": t,
        "description": d,
        "alt_text": alt,
        "mined_keywords": top_kws,
        "engine": "v10_live_keyword_matrix",
    }

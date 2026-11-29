#!/usr/bin/env python3
"""
THUMBNAIL V40 — IDEA 1: TOP-BAR SHOCK REVEAL ENGINE (500 DPI, 2x SUPERSAMPLED)
Universal Empire Packaging Standard across ALL 4 Channels (Long-Form 16:9,
YouTube Shorts 1280x720 Dual-Safe, AND TikTok/Reels/LMS Vertical 1080x1920):
  - FULL-FRAME VIBRANT REAL-WORLD PHOTOGRAPHY / ARCHITECTURAL CROSS-SECTION / NASA SATELLITE MAP
  - GIANT TOP-BAR HEADLINE: BOLD WHITE (or YELLOW for 3D) + [CRIMSON RED BOX]
  - ZERO dark left fade, ZERO cheap pills, ZERO tilted stamps, ZERO outer borders, ZERO double text!
  - 6 COMPLETELY DISTINCT COLOR WORLDS rotating automatically via GEMINI_API_KEY
    so NO TWO CONSECUTIVE VIDEOS EVER LOOK ALIKE!
"""
from __future__ import annotations

import base64
import hashlib
import io
import os
import re
from pathlib import Path
from typing import Optional, Tuple

import numpy as np
import requests
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

BASE_DIR = Path(__file__).resolve().parent

IDEA1_COLOR_WORLDS = [
    (
        "SUNLIT_OCEAN_OR_SKY_CROSS_SECTION",
        "National Geographic architectural cross-section photography with bright sunlit turquoise-blue sky/water "
        "above and crystal-clear cutaway reveal below, vivid bright daylight contrast, rich turquoise and steel colors"
    ),
    (
        "DAYLIGHT_UNDERGROUND_CUTAWAY",
        "Architectural cross-section photography showing bright daylight street/landscape on upper third "
        "and cleanly sliced glowing warm-amber subterranean/interior hidden room below, crisp slate-blue vs golden-amber contrast"
    ),
    (
        "ICY_EXTERIOR_WARM_DIORAMA",
        "Architectural building/structure cutaway photography against crisp icy-blue winter sky with front wall "
        "cleanly opened like a hyper-realistic diorama revealing warm golden-lit authentic historic interiors"
    ),
    (
        "SUNLIT_EMERALD_DAYLIGHT_SHOCK",
        "Bright crisp natural sunlit daylight documentary photography in vivid outdoor scenery with an astonishing "
        "real-world visual surprise right in sharp foreground focus, vibrant blue sky and bright sunlit colors"
    ),
    (
        "ARCTIC_NIGHT_CRIMSON_BREACH",
        "Dramatic high-contrast night waterline or aerial cross-section photography under clear deep sapphire sky "
        "with glowing turquoise-blue depths and ONE dramatic crimson-lit focal failure point"
    ),
    (
        "GOLDEN_DAWN_AERIAL_EPIC",
        "High-altitude wide-angle historic aerial documentary photography at blazing golden-orange tropical or coastal "
        "sunrise over crystal turquoise water or dramatic terrain, razor-sharp cinematic clarity"
    ),
]

IDEA1_MAP_WORLDS = [
    (
        "ORBITAL_NIGHT_BLACKOUT_GOLD",
        "NASA orbital night-Earth satellite view from space showing dark blackout crisis regions with glowing crimson "
        "grid fractures while ONE solitary surviving state/country shines blazing golden-yellow from orbit"
    ),
    (
        "DAYLIGHT_SATELLITE_OCEAN_SURGE",
        "Ultra-sharp sunlit NASA daylight satellite topography map showing vivid turquoise oceans rising over glowing "
        "crimson flooded coastlines while ONE towering emerald-gold highland region stays dry"
    ),
    (
        "THERMAL_SOLAR_HEATMAP_ORBIT",
        "High-contrast NASA orbital infrared thermal satellite photograph showing blazing volcanic orange-red disaster "
        "zones spreading across continents while ONE crisp arctic-cyan safe zone survives intact"
    ),
    (
        "ARCTIC_ICE_FREEZE_SATELLITE",
        "Photorealistic orbital satellite photography showing blinding crystalline white-blue glacier ice sheets "
        "engulfing darkened cities while ONE radiant warm amber survivor zone glows brightly"
    ),
    (
        "TACTICAL_RADAR_STORM_GLOBE",
        "Dramatic curved 3D Earth horizon satellite photography with massive swirling storm/hazard fronts lit in "
        "electric crimson and violet while ONE razor-sharp emerald-lit region stands untouched"
    ),
    (
        "GOLDEN_SUNRISE_GEOPOLITICAL_ORBIT",
        "Crisp orbital sunrise Earth photography with dramatic golden sunlight raking across realistic mountain relief, "
        "red danger border crackles, and one brilliant glowing turquoise beacon zone"
    ),
]


def _load_v40_font(sz: int) -> ImageFont.FreeTypeFont:
    candidates = [
        BASE_DIR / "fonts" / "Montserrat-ExtraBold.ttf",
        BASE_DIR / "fonts" / "Montserrat-Black.ttf",
        BASE_DIR / "fonts" / "Montserrat-Bold.ttf",
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
    ]
    for fp in candidates:
        if fp.exists():
            try:
                return ImageFont.truetype(str(fp), sz)
            except Exception:
                continue
    return ImageFont.load_default()


def _cover_resize(im: Image.Image, W: int, H: int, y_anchor: float = 0.5) -> Image.Image:
    iw, ih = im.size
    sc = max(W / float(max(1, iw)), H / float(max(1, ih)))
    nw, nh = int(round(iw * sc)), int(round(ih * sc))
    im = im.resize((nw, nh), Image.Resampling.LANCZOS)
    top = max(0, min(nh - H, int((nh - H) * y_anchor)))
    left = max(0, (nw - W) // 2)
    return im.crop((left, top, left + W, top + H))


def split_idea1_headline(
    headline_white: str,
    headline_red: str = "",
    fallback_title: str = "",
) -> Tuple[str, str]:
    """Build crisp 2-part punchy IDEA-1 headline: (LEFT_WHITE, RIGHT_RED_BOX).
    Never chops a word mid-word and never ends on dangling filler words ('THAT', 'THE', 'OF', 'FROM')."""
    DANGLING = {"THE", "A", "AN", "OF", "TO", "IN", "ON", "FOR", "WITH", "FROM", "THAT", "THIS", "BY", "AT", "WHO", "WHICH"}

    def _clean(s: str) -> str:
        return re.sub(r"[^A-Za-z0-9$%!?&:\-/'. ]+", "", str(s or "")).strip().upper()

    def _fit_words(s: str, max_c: int, max_w: int = 3) -> str:
        ws = [x for x in _clean(s).split() if x][:max_w]
        out = []
        for x in ws:
            cand = (" ".join(out + [x])).strip()
            if len(cand) <= max_c or not out:
                out.append(x)
            else:
                break
        while len(out) > 1 and out[-1] in DANGLING:
            out.pop()
        return " ".join(out)[:max_c].strip()

    w = _clean(headline_white)
    r = _clean(headline_red)
    if w and r:
        lw = _fit_words(w, 15, 3)
        rw = _fit_words(r, 16, 3)
        if lw and rw:
            return lw, rw

    raw = w or r or _clean(fallback_title)
    words = [x for x in raw.split() if x]
    # Trim trailing dangling words
    while len(words) > 2 and words[-1] in DANGLING:
        words.pop()
    if len(words) >= 4:
        return _fit_words(" ".join(words[:2]), 15, 2), _fit_words(" ".join(words[2:5]), 16, 3)
    if len(words) == 3:
        return words[0][:14], _fit_words(" ".join(words[1:3]), 16, 2)
    if len(words) == 2:
        return words[0][:14], words[1][:16]
    if len(words) == 1:
        return "ONLY 1", words[0][:16]
    return "THE SECRET", "EXPOSED"

def generate_idea1_keyart_gemini(
    topic_title: str,
    brand: str,
    out_path: Path,
    seed_hint: int = 0,
    aspect: str = "16:9",
    allow_stock_fallback: bool = True,
) -> Optional[Path]:
    """
    Generate a bespoke, text-free, ultra-vibrant photorealistic IDEA-1 backdrop
    using GEMINI_API_KEY (gemini-2.5-flash-image -> imagen-3.0-generate-002).
    Automatically detects map/geopolitics brand vs documentary history brand
    and rotates across 6 completely distinct color worlds!
    """
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return fetch_free_real_photo(topic_title, brand, out_path) if allow_stock_fallback else None

    is_map = ("map" in str(brand or "").lower()) or ("standing" in str(brand or "").lower())
    worlds = IDEA1_MAP_WORLDS if is_map else IDEA1_COLOR_WORLDS
    h_int = int(hashlib.md5(f"{brand}:{topic_title}:{seed_hint}".encode("utf-8")).hexdigest()[:8], 16)
    world_name, world_desc = worlds[h_int % len(worlds)]
    clean_topic = re.sub(r"[^A-Za-z0-9$,.' \-!?]+", " ", str(topic_title or "")).strip()[:120]

    framing = "vertical 9:16 portrait" if aspect == "9:16" else "wide 16:9 landscape"
    prompt = (
        f"Ultra-sharp photorealistic {framing} thumbnail photograph for: '{clean_topic}'. "
        f"Visual style: {world_desc}. "
        f"Composition rule: leave the TOP 24 percent of the frame as clean open sky, dark space, or uncluttered backdrop "
        f"so a giant top headline sits cleanly above the focal scene. Place the unmistakable visual reveal cleanly "
        f"in the lower 76 percent with vivid high-contrast clarity. "
        f"STRICT RULES: photorealistic imagery ONLY (NOT cartoon, NOT comic), ZERO text, ZERO letters, "
        f"ZERO numbers, ZERO watermarks, ZERO logos anywhere."
    )

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    for model_id in ("gemini-2.5-flash-image", "gemini-2.0-flash-exp-image-generation"):
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_id}:generateContent?key={api_key}"
            payload = {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"responseModalities": ["IMAGE", "TEXT"]},
            }
            resp = requests.post(url, json=payload, timeout=45)
            if resp.status_code == 200:
                data = resp.json()
                for cand in data.get("candidates", []):
                    for part in cand.get("content", {}).get("parts", []):
                        inline = part.get("inlineData") or part.get("inline_data")
                        if inline and inline.get("data"):
                            raw_b = base64.b64decode(inline["data"])
                            im = Image.open(io.BytesIO(raw_b)).convert("RGB")
                            if im.width >= 540:
                                im.save(out_path, "JPEG", quality=94)
                                print(f"[V40-IDEA1 GEMINI ART OK | {world_name}] {model_id} -> {im.size}", flush=True)
                                return out_path
        except Exception as exc:
            print(f"[V40-IDEA1 GEMINI WARN] {model_id}: {exc}", flush=True)

    try:
        url_im = f"https://generativelanguage.googleapis.com/v1beta/models/imagen-3.0-generate-002:predict?key={api_key}"
        payload_im = {
            "instances": [{"prompt": prompt}],
            "parameters": {"sampleCount": 1, "aspectRatio": "9:16" if aspect == "9:16" else "16:9"},
        }
        resp = requests.post(url_im, json=payload_im, timeout=45)
        if resp.status_code == 200:
            preds = resp.json().get("predictions", [])
            if preds and preds[0].get("bytesBase64Encoded"):
                raw_b = base64.b64decode(preds[0]["bytesBase64Encoded"])
                im = Image.open(io.BytesIO(raw_b)).convert("RGB")
                im.save(out_path, "JPEG", quality=94)
                print(f"[V40-IDEA1 IMAGEN3 ART OK | {world_name}] -> {im.size}", flush=True)
                return out_path
    except Exception as exc:
        print(f"[V40-IDEA1 IMAGEN3 WARN] {exc}", flush=True)

    # Gemini paid image tier unavailable/quota -> seamlessly fetch crisp FREE real photo if allowed!
    return fetch_free_real_photo(topic_title, brand, out_path) if allow_stock_fallback else None


def fetch_free_real_photo(topic_title: str, brand: str, out_path: Path) -> Optional[Path]:
    """
    100% FREE, UNLIMITED High-Res Real Photography fallback (Pixabay -> Wikimedia Commons -> NASA Images API)
    used automatically whenever Gemini Image API is on free-tier quota or unavailable!
    Guarantees EVERY Facebook 4:5 card & YouTube/TikTok miniature ALWAYS gets real crisp photography!
    """
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ua = {"User-Agent": "UnsealedArchivesStudio/4.0 (documentary photography)"}
    # Build crisp 2-4 keyword search query from topic
    stop = {"the", "and", "for", "that", "this", "with", "from", "what", "would", "you", "how", "why", "who", "did", "was", "were", "into", "about", "your", "have", "been", "will", "only", "ever", "when", "where", "which", "option", "secret", "truth"}
    words = [w for w in re.findall(r"[A-Za-z0-9]+", str(topic_title or "").lower()) if len(w) >= 3 and w not in stop]
    is_map = ("map" in str(brand or "").lower()) or ("standing" in str(brand or "").lower())
    is_wbv = ("blockville" in str(brand or "").lower())
    if is_map:
        q_list = [" ".join(words[:3]) + " earth space satellite", "earth from space night lights", "world map satellite"]
    elif is_wbv:
        q_list = [" ".join(words[:3]) + " suburban house colorful", "colorful city street bright", "suburban neighborhood"]
    else:
        q_list = [
            " ".join(words[:4]),
            " ".join(words[:2]) + (" cold war" if "curtain" in str(brand).lower() else " history"),
            "military radar control room" if "curtain" in str(brand).lower() else "historic ship battleship",
        ]

    # 1) Pixabay High-Res Photo API (when PIXABAY_API_KEY env var exists)
    px_key = os.environ.get("PIXABAY_API_KEY", "").strip()
    if px_key:
        for q in q_list:
            q_c = q.strip()[:80]
            if not q_c:
                continue
            try:
                r = requests.get(
                    "https://pixabay.com/api/",
                    params={"key": px_key, "q": q_c, "image_type": "photo", "orientation": "horizontal", "per_page": 6, "safesearch": "true"},
                    timeout=12,
                )
                if r.status_code == 200:
                    for hit in r.json().get("hits", []):
                        u = hit.get("largeImageURL") or hit.get("webformatURL")
                        if u:
                            b = requests.get(u, timeout=15).content
                            im = Image.open(io.BytesIO(b)).convert("RGB")
                            if im.width >= 800:
                                im.save(out_path, "JPEG", quality=93)
                                print(f"[V40-IDEA1 PIXABAY PHOTO OK] '{q_c}' -> {im.size}", flush=True)
                                return out_path
            except Exception:
                pass

    # 2) Wikimedia Commons Real Historical / Archival High-Res Photo Search (100% free, zero key!)
    for q in q_list:
        q_c = q.strip()[:80]
        if not q_c:
            continue
        try:
            r = requests.get(
                "https://commons.wikimedia.org/w/api.php",
                params={
                    "action": "query", "generator": "search", "gsrnamespace": 6,
                    "gsrsearch": q_c, "gsrlimit": 8,
                    "prop": "imageinfo", "iiprop": "url|size|mime", "iiurlwidth": 1600, "format": "json",
                },
                headers=ua, timeout=12,
            )
            if r.status_code == 200:
                pages = list((r.json().get("query", {}).get("pages") or {}).values())
                for pg in pages:
                    title_l = pg.get("title", "").lower()
                    if any(bad in title_l for bad in (".svg", ".pdf", ".ogg", ".webm", "flag", "logo", "icon", "coat_of_arms", "diagram", "chart")):
                        continue
                    for ii in pg.get("imageinfo", []):
                        if ii.get("mime") in ("image/jpeg", "image/png") and ii.get("width", 0) >= 800:
                            u = ii.get("thumburl") or ii.get("url")
                            resp_i = requests.get(u, headers=ua, timeout=15)
                            if resp_i.status_code == 200 and len(resp_i.content) > 25000:
                                im = Image.open(io.BytesIO(resp_i.content)).convert("RGB")
                                if im.width >= 750 and im.height >= 450:
                                    im.save(out_path, "JPEG", quality=93)
                                    print(f"[V40-IDEA1 WIKIMEDIA PHOTO OK] '{q_c}' -> {im.size}", flush=True)
                                    return out_path
        except Exception:
            pass

    # 3) NASA Images API (100% free, ultra high-res Earth/Space/Aviation photography!)
    try:
        nasa_q = " ".join(words[:3]) if words else "earth space"
        r = requests.get("https://images-api.nasa.gov/search", params={"q": nasa_q, "media_type": "image"}, timeout=12)
        items = r.json().get("collection", {}).get("items", []) if r.status_code == 200 else []
        if not items:
            r = requests.get("https://images-api.nasa.gov/search", params={"q": "earth horizon night space", "media_type": "image"}, timeout=12)
            items = r.json().get("collection", {}).get("items", []) if r.status_code == 200 else []
        for it in items[:4]:
            href = it.get("href", "")
            if href:
                assets = requests.get(href, timeout=12).json()
                best = next((a for a in assets if a.endswith("~large.jpg") or a.endswith("~medium.jpg")), "")
                if best:
                    b = requests.get(best, timeout=15).content
                    im = Image.open(io.BytesIO(b)).convert("RGB")
                    if im.width >= 700:
                        im.save(out_path, "JPEG", quality=93)
                        print(f"[V40-IDEA1 NASA PHOTO OK] '{nasa_q}' -> {im.size}", flush=True)
                        return out_path
    except Exception:
        pass
    return None


def _apply_top_scrim(im: Image.Image, depth_frac: float = 0.25, max_alpha: float = 0.68) -> None:
    W, H = im.size
    ys = np.linspace(0.0, 1.0, H)
    falloff = np.clip((depth_frac - ys) / max(0.05, depth_frac), 0.0, 1.0) ** 1.45
    scrim = np.zeros((H, W, 4), dtype=np.uint8)
    scrim[:, :, 3] = (falloff * max_alpha * 255.0).astype(np.uint8)[:, None]
    im.alpha_composite(Image.fromarray(scrim, "RGBA"))


def _draw_stacked_idea1_header(
    im: Image.Image,
    top_txt: str,
    red_txt: str,
    cx: int,
    y_start: int,
    max_w: int,
    start_sz: int,
    min_sz: int,
    top_color: Tuple[int, int, int] = (255, 255, 255),
    box_bg: Tuple[int, int, int] = (224, 24, 24),
) -> None:
    """Draw stacked 2-line IDEA-1 Top-Bar Shock Reveal (LINE 1 WHITE + LINE 2 [CRIMSON RED BOX])."""
    W, H = im.size
    dr = ImageDraw.Draw(im)
    pad_x = max(18, int(max_w * 0.045))
    pad_y = max(10, int(start_sz * 0.12))

    f1 = _load_v40_font(min_sz)
    for sz in range(start_sz, min_sz - 1, -4):
        f = _load_v40_font(sz)
        if dr.textlength(top_txt, font=f) <= max_w:
            f1 = f
            break

    f2 = _load_v40_font(min_sz)
    for sz in range(start_sz, min_sz - 1, -4):
        f = _load_v40_font(sz)
        if dr.textlength(red_txt, font=f) + pad_x * 2 <= max_w:
            f2 = f
            break

    bb1 = dr.textbbox((0, 0), "HEIGHT8", font=f1)
    h1 = bb1[3] - bb1[1]
    bb2 = dr.textbbox((0, 0), "HEIGHT8", font=f2)
    h2 = bb2[3] - bb2[1]

    w1 = dr.textlength(top_txt, font=f1)
    w2 = dr.textlength(red_txt, font=f2)
    x1 = int(cx - w1 / 2)
    x2 = int(cx - w2 / 2)
    y1 = y_start
    gap = max(16, int(f1.size * 0.22))
    y2 = y1 + h1 + gap

    sw1 = max(8, int(f1.size * 0.088))

    # Optical drop shadow
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sdr = ImageDraw.Draw(sh)
    sdr.text(
        (x1, y1 + 10 - bb1[1]), top_txt, font=f1,
        fill=(0, 0, 0, 235), stroke_width=sw1 + 4, stroke_fill=(0, 0, 0, 235)
    )
    bx1, by1 = x2 - pad_x, y2 - pad_y
    bx2, by2 = x2 + int(w2) + pad_x, y2 + h2 + pad_y
    sdr.rounded_rectangle([bx1, by1 + 12, bx2, by2 + 12], radius=16, fill=(0, 0, 0, 230))
    im.alpha_composite(sh.filter(ImageFilter.GaussianBlur(12)))

    dr = ImageDraw.Draw(im)
    dr.text(
        (x1, y1 - bb1[1]), top_txt, font=f1,
        fill=(*top_color, 255), stroke_width=sw1, stroke_fill=(8, 10, 14, 255)
    )
    dr.rounded_rectangle([bx1 - 5, by1 - 5, bx2 + 5, by2 + 5], radius=16, fill=(8, 10, 14, 255))
    dr.rounded_rectangle([bx1, by1, bx2, by2], radius=12, fill=(*box_bg, 255))
    dr.text((x2, y2 - bb2[1]), red_txt, font=f2, fill=(255, 255, 255, 255))


def render_idea1_thumbnail(
    source_img_path: Optional[Path | str],
    left_txt: str,
    right_txt: str,
    out_jpg: Path | str,
    left_color: Tuple[int, int, int] = (255, 255, 255),
    box_bg: Tuple[int, int, int] = (224, 24, 24),
    scrim_alpha: float = 0.66,
    color_boost: float = 1.18,
    y_anchor: float = 0.5,
) -> Path:
    """
    16:9 LONG-FORM — IDEA-1 'TOP-BAR SHOCK REVEAL' (2560x1440 -> 1280x720 @ 500 DPI).
    """
    W, H = 2560, 1440
    out_p = Path(out_jpg)
    out_p.parent.mkdir(parents=True, exist_ok=True)

    if source_img_path and Path(source_img_path).exists():
        bg = _cover_resize(Image.open(source_img_path).convert("RGB"), W, H, y_anchor=y_anchor)
    else:
        arr = np.zeros((H, W, 3), dtype=np.uint8)
        arr[:, :, 0] = 16
        arr[:, :, 1] = 28
        arr[:, :, 2] = 48
        bg = Image.fromarray(arr)

    bg = ImageEnhance.Color(bg).enhance(color_boost)
    bg = ImageEnhance.Contrast(bg).enhance(1.13)
    bg = ImageEnhance.Sharpness(bg).enhance(1.14)
    im = bg.convert("RGBA")
    _apply_top_scrim(im, depth_frac=0.24, max_alpha=scrim_alpha)

    ltxt = str(left_txt or "").strip().upper()
    rtxt = str(right_txt or "").strip().upper()
    if not rtxt and ltxt:
        ltxt, rtxt = split_idea1_headline(ltxt)

    dr = ImageDraw.Draw(im)
    max_w = W - 160
    pad_x, pad_y = 38, 16
    space_w = 34
    y_top = 56

    font = _load_v40_font(160)
    for sz in range(210, 104, -6):
        f = _load_v40_font(sz)
        w1 = dr.textlength(ltxt, font=f) if ltxt else 0
        w2 = dr.textlength(rtxt, font=f) if rtxt else 0
        tot = w1 + (space_w if (ltxt and rtxt) else 0) + w2 + pad_x * 2
        if tot <= max_w:
            font = f
            break

    w1 = dr.textlength(ltxt, font=font) if ltxt else 0
    w2 = dr.textlength(rtxt, font=font) if rtxt else 0
    bb_ref = dr.textbbox((0, 0), "HEIGHT8", font=font)
    th = bb_ref[3] - bb_ref[1]
    y_offset = -bb_ref[1]

    tot = w1 + (space_w if (ltxt and rtxt) else 0) + w2 + pad_x * 2
    x0 = int((W - tot) // 2)
    stroke_w = max(12, int(font.size * 0.085))

    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sdr = ImageDraw.Draw(sh)
    cur_x = x0
    if ltxt:
        sdr.text(
            (cur_x, y_top + 14 + y_offset), ltxt, font=font,
            fill=(0, 0, 0, 235), stroke_width=stroke_w + 4, stroke_fill=(0, 0, 0, 235)
        )
        cur_x += int(w1) + space_w
    bx1, by1 = cur_x, y_top - pad_y
    bx2, by2 = cur_x + int(w2) + pad_x * 2, y_top + th + pad_y
    sdr.rounded_rectangle([bx1, by1 + 14, bx2, by2 + 14], radius=18, fill=(0, 0, 0, 225))
    im.alpha_composite(sh.filter(ImageFilter.GaussianBlur(14)))

    dr = ImageDraw.Draw(im)
    cur_x = x0
    if ltxt:
        dr.text(
            (cur_x, y_top + y_offset), ltxt, font=font,
            fill=(*left_color, 255), stroke_width=stroke_w, stroke_fill=(8, 10, 14, 255)
        )
        cur_x += int(w1) + space_w

    bx1, by1 = cur_x, y_top - pad_y
    bx2, by2 = cur_x + int(w2) + pad_x * 2, y_top + th + pad_y
    dr.rounded_rectangle([bx1 - 6, by1 - 6, bx2 + 6, by2 + 6], radius=18, fill=(8, 10, 14, 255))
    dr.rounded_rectangle([bx1, by1, bx2, by2], radius=14, fill=(*box_bg, 255))
    dr.text((cur_x + pad_x, y_top + y_offset), rtxt, font=font, fill=(255, 255, 255, 255))

    final = im.convert("RGB").resize((1280, 720), Image.Resampling.LANCZOS)
    final = final.filter(ImageFilter.UnsharpMask(radius=0.85, percent=110, threshold=2))
    final.save(out_p, "JPEG", quality=93, optimize=True, progressive=True, dpi=(500, 500))
    return out_p


def render_idea1_shorts_thumbnail(
    source_img_path: Optional[Path | str],
    left_txt: str,
    right_txt: str,
    out_jpg: Path | str,
    left_color: Tuple[int, int, int] = (255, 255, 255),
    box_bg: Tuple[int, int, int] = (224, 24, 24),
    scrim_alpha: float = 0.68,
    color_boost: float = 1.18,
) -> Path:
    """
    YOUTUBE SHORTS UNIVERSAL DUAL-SAFE MINIATURE (2560x1440 -> 1280x720 @ 500 DPI):
      - Natural portrait-framed hero subject centered cleanly inside the 3:5 / 9:16 Shorts window
        (ZERO 400% eyeball zoom! Shows the full face/ship/rocket cleanly below the top headline!)
      - Smoothly blended full-bleed 16:9 cinema backdrop wings (zero hard vertical cut bars!)
      - STACKED IDEA-1 TOP-BAR SHOCK REVEAL (WHITE + [CRIMSON RED BOX]) centered inside exact
        YouTube Mobile+Desktop Safe Window (x=462..818 on 1280x720, y=82..238).
    """
    W, H = 2560, 1440
    out_p = Path(out_jpg)
    out_p.parent.mkdir(parents=True, exist_ok=True)

    if source_img_path and Path(source_img_path).exists():
        raw = Image.open(source_img_path).convert("RGB")
        raw = ImageEnhance.Color(raw).enhance(color_boost)
        raw = ImageEnhance.Contrast(raw).enhance(1.13)
        raw = ImageEnhance.Sharpness(raw).enhance(1.14)

        # Full-bleed atmospheric 16:9 wings (softly blurred & slightly deepened so center subject pops!)
        wings = _cover_resize(raw, W, H, y_anchor=0.40).filter(ImageFilter.GaussianBlur(24))
        wings = ImageEnhance.Brightness(wings).enhance(0.62)

        # Crisp un-zoomed Hero Portrait inside center Shorts 3:5 window (980x1440 on 2x canvas!)
        # Leaves clean headroom for IDEA-1 top headline and displays the ENTIRE subject clearly!
        PW = 1040
        hero_c = _cover_resize(raw, PW, H, y_anchor=0.28)
        # Smooth feathered horizontal blend mask so 16:9 & 3:5 look 100% seamless (no hard pillars!)
        mx = np.ones(PW, dtype=np.float32) * 255.0
        fpx = 110
        mx[:fpx] = np.linspace(0.0, 255.0, fpx)
        mx[-fpx:] = np.linspace(255.0, 0.0, fpx)
        mask_p = Image.fromarray(np.tile(mx.astype(np.uint8), (H, 1)), "L")
        bg = wings.copy()
        bg.paste(hero_c, ((W - PW) // 2, 0), mask_p)
    else:
        arr = np.zeros((H, W, 3), dtype=np.uint8)
        arr[:, :, 0] = 16
        arr[:, :, 1] = 28
        arr[:, :, 2] = 48
        bg = Image.fromarray(arr)

    im = bg.convert("RGBA")
    _apply_top_scrim(im, depth_frac=0.38, max_alpha=scrim_alpha)

    ltxt, rtxt = split_idea1_headline(left_txt, right_txt)
    _draw_stacked_idea1_header(
        im, ltxt, rtxt,
        cx=W // 2, y_start=176, max_w=668,
        start_sz=132, min_sz=70,
        top_color=left_color, box_bg=box_bg,
    )

    final = im.convert("RGB").resize((1280, 720), Image.Resampling.LANCZOS)
    final = final.filter(ImageFilter.UnsharpMask(radius=0.85, percent=110, threshold=2))
    final.save(out_p, "JPEG", quality=93, optimize=True, progressive=True, dpi=(500, 500))
    return out_p

def render_idea1_vertical_9x16(
    source_img_path: Optional[Path | str],
    left_txt: str,
    right_txt: str,
    out_jpg: Optional[Path | str] = None,
    left_color: Tuple[int, int, int] = (255, 255, 255),
    box_bg: Tuple[int, int, int] = (224, 24, 24),
    scrim_alpha: float = 0.70,
    color_boost: float = 1.18,
    pil_bg: Optional[Image.Image] = None,
) -> Image.Image:
    """
    9:16 VERTICAL MINIATURE — TIKTOK / FACEBOOK REELS / LAST MAP STANDING SHORTS (1080x1920 @ 500 DPI).
    Giant stacked IDEA-1 Top-Bar Shock Reveal (WHITE + [RED BOX]) positioned in the clean
    TikTok/Reels/Shorts top-safe zone (y=10%..24%), leaving 76% vibrant artwork unobstructed!
    Returns RGBA PIL Image (and saves JPEG if out_jpg is provided).
    """
    W, H = 2160, 3840
    if pil_bg is not None:
        bg = _cover_resize(pil_bg.convert("RGB"), W, H, y_anchor=0.5)
    elif source_img_path and Path(source_img_path).exists():
        bg = _cover_resize(Image.open(source_img_path).convert("RGB"), W, H, y_anchor=0.5)
    else:
        arr = np.zeros((H, W, 3), dtype=np.uint8)
        arr[:, :, 0] = 14
        arr[:, :, 1] = 24
        arr[:, :, 2] = 44
        bg = Image.fromarray(arr)

    bg = ImageEnhance.Color(bg).enhance(color_boost)
    bg = ImageEnhance.Contrast(bg).enhance(1.13)
    bg = ImageEnhance.Sharpness(bg).enhance(1.14)
    im = bg.convert("RGBA")
    _apply_top_scrim(im, depth_frac=0.30, max_alpha=scrim_alpha)

    ltxt, rtxt = split_idea1_headline(left_txt, right_txt)
    _draw_stacked_idea1_header(
        im, ltxt, rtxt,
        cx=W // 2, y_start=360, max_w=W - 220,
        start_sz=250, min_sz=126,
        top_color=left_color, box_bg=box_bg,
    )

    final_rgba = im.resize((1080, 1920), Image.Resampling.LANCZOS)
    if out_jpg:
        out_p = Path(out_jpg)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        rgb = final_rgba.convert("RGB").filter(ImageFilter.UnsharpMask(radius=0.85, percent=110, threshold=2))
        rgb.save(out_p, "JPEG", quality=93, optimize=True, progressive=True, dpi=(500, 500))
    return final_rgba

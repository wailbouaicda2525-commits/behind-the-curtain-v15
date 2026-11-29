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


def _cover_resize(im: Image.Image, W: int, H: int, y_anchor: float = 0.42, x_anchor: float = 0.50) -> Image.Image:
    iw, ih = im.size
    sc = max(W / float(max(1, iw)), H / float(max(1, ih)))
    nw, nh = max(W, int(round(iw * sc))), max(H, int(round(ih * sc)))
    resized = im.resize((nw, nh), Image.Resampling.LANCZOS)
    x0 = max(0, min(nw - W, int((nw - W) * x_anchor)))
    y0 = max(0, min(nh - H, int((nh - H) * y_anchor)))
    return resized.crop((x0, y0, x0 + W, y0 + H))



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

def _strip_letterbox(img: Image.Image) -> Image.Image:
    """Auto-remove uniform dark top/bottom letterbox bars sometimes emitted by cinema models."""
    arr = np.asarray(img.convert("RGB"), dtype=np.float32)
    h, w, _ = arr.shape
    row_mean = arr.mean(axis=(1, 2))
    row_std = arr.std(axis=(1, 2))
    top = 0
    while top < int(h * 0.16) and row_mean[top] < 14.0 and row_std[top] < 10.0:
        top += 1
    bot = h - 1
    while bot > int(h * 0.84) and row_mean[bot] < 14.0 and row_std[bot] < 10.0:
        bot -= 1
    if top > 6 or (h - 1 - bot) > 6:
        return img.crop((0, max(0, top - 2), w, min(h, bot + 3)))
    return img


def _build_idea1_cinematic_prompt(topic_title: str, brand: str, aspect: str = "16:9") -> str:
    """Build a Hollywood IDEA-1 hyper-real cinematic / architectural cutaway prompt tailored to each channel."""
    clean_topic = re.sub(r"[^A-Za-z0-9 ,:'\-]", " ", str(topic_title or "")).strip()[:140]
    b = str(brand or "").lower()
    comp = (
        "vertical 3:5 portrait composition with clean dark dramatic sky in upper third for headroom"
        if aspect == "9:16"
        else ("vertical 4:5 editorial poster composition with clean dark sky in upper quarter for headroom"
              if aspect == "4:5"
              else "wide 16:9 widescreen theatrical composition with clean dark sky in upper quarter for headroom")
    )
    if "map" in b or "lms" in b:
        return (
            f"Ultra-detailed photorealistic 8K orbital 3D geopolitical map diorama key art for '{clean_topic}', {comp}: "
            "dramatic view of Earth terrain from low orbit with glowing golden city lights, stark dark blackout zones, "
            "luminous turquoise coastlines and vivid crimson alert borders, NASA Blue Marble 3D relief realism, "
            "vibrant high-contrast volumetric lighting, full bleed edge-to-edge frame, "
            "NO black bars, NO letterbox, NO text, NO words, NO letters, NO watermark"
        )
    if "block" in b or "wbv" in b:
        return (
            f"Ultra-detailed 8K stylized 3D Pixar-grade miniature isometric city diorama key art for '{clean_topic}', {comp}: "
            "vibrant glowing neon urban block-world comedy scene, crisp playful 3D architectural buildings, "
            "expressive stylized miniature city chaos, dramatic twilight teal and blazing amber cinematic studio lighting, "
            "full bleed edge-to-edge frame, NO black bars, NO letterbox, NO text, NO words, NO letters, NO watermark"
        )
    # Default: Behind The Curtain / History Unsealed (National Geographic / Hollywood IDEA-1 Cutaway & Historical Drama!)
    return (
        f"Ultra-detailed photorealistic 8K cinematic historical documentary key art depicting '{clean_topic}', {comp}: "
        "dramatic Hollywood historical diorama or architectural cross-section scene in rich vivid teal and warm glowing amber volumetric lighting, "
        "crisp hyper-realistic 8K cinema photography, dramatic focal hero subject in lower two-thirds, "
        "full bleed edge-to-edge frame, NO black bars, NO letterbox, NO vintage sepia border, "
        "NO text, NO words, NO letters, NO numbers, NO watermark"
    )


def _generate_hf_gradio_flux(prompt: str, aspect: str, out_path: Path, prefer_fast: bool = False) -> Optional[Path]:
    """
    100% FREE Zero-Key HuggingFace ZeroGPU FLUX.1 / SD 3.5 Turbo cinematic key-art generator.
    Generates true IDEA-1 8K photorealistic artwork in 4-10s directly from any GitHub Actions runner!
    """
    import json
    import requests

    if aspect == "9:16":
        w_m, h_m = 768, 1280
        w_s, h_s = 576, 1024
    elif aspect == "4:5":
        w_m, h_m = 896, 1120
        w_s, h_s = 832, 1024
    else:
        w_m, h_m = 1280, 720
        w_s, h_s = 1024, 576

    neg = "text, letters, words, watermark, signature, black bars, letterbox, border, blurry, lowres, cartoon, anime"
    s_merged  = ("FLUX.1-merged",  "https://multimodalart-flux-1-merged.hf.space", "/infer", [prompt, 0, True, w_m, h_m, 3.5, 8])
    s_schnell = ("FLUX.1-schnell", "https://black-forest-labs-flux-1-schnell.hf.space", "/infer", [prompt, 0, True, w_s, h_s, 4])
    s_sd35    = ("SD-3.5-Turbo",   "https://stabilityai-stable-diffusion-3-5-large-turbo.hf.space", "/infer", [prompt, neg, 0, True, w_s, h_s, 0.0, 4])
    spaces = [s_schnell, s_sd35, s_merged] if prefer_fast else [s_merged, s_schnell, s_sd35]
    hf_tok = (os.environ.get("HF_TOKEN") or os.environ.get("HUGGINGFACE_TOKEN") or "").strip()
    hdrs = {"Authorization": f"Bearer {hf_tok}"} if hf_tok else {}

    for label, base, ep, data in spaces:
        try:
            r = requests.post(f"{base}/gradio_api/call{ep}", json={"data": data}, headers=hdrs, timeout=20)
            if r.status_code != 200:
                continue
            eid = r.json().get("event_id")
            if not eid:
                continue
            with requests.get(f"{base}/gradio_api/call{ep}/{eid}", headers=hdrs, stream=True, timeout=65) as sr:
                ev = None
                for line in sr.iter_lines(decode_unicode=True):
                    if not line:
                        continue
                    if line.startswith("event:"):
                        ev = line.split(":", 1)[1].strip()
                    elif line.startswith("data:") and ev in ("complete", "error"):
                        if ev == "complete":
                            arr = json.loads(line.split(":", 1)[1].strip())
                            img_obj = arr[0] if isinstance(arr, list) else arr
                            img_url = img_obj.get("url") if isinstance(img_obj, dict) else None
                            if img_url:
                                ir = requests.get(img_url, headers=hdrs, timeout=25)
                                if ir.status_code == 200 and len(ir.content) > 12000:
                                    im = _strip_letterbox(Image.open(io.BytesIO(ir.content)).convert("RGB"))
                                    out_path.parent.mkdir(parents=True, exist_ok=True)
                                    im.save(out_path, "JPEG", quality=94)
                                    print(f"[V40-IDEA1 {label} AI ART OK] {im.size} -> {out_path.name}", flush=True)
                                    return out_path
                        break
        except Exception:
            continue
    return None


def _generate_ai_horde_art(prompt: str, aspect: str, out_path: Path, max_wait_s: int = 55) -> Optional[Path]:
    """Unlimited 100% free anonymous GPU fallback (AI Horde) if HF ZeroGPU IP quota is temporarily busy."""
    import time
    import requests

    if aspect == "9:16":
        w, h = 576, 960
    elif aspect == "4:5":
        w, h = 640, 832
    else:
        w, h = 960, 576

    hdr = {"apikey": os.environ.get("AI_HORDE_API_KEY") or "0000000000", "Client-Agent": "empire-v40:1.0:autopilot"}
    payload = {
        "prompt": prompt + " ### text, words, letters, watermark, black bars, border, blurry, cartoon, anime",
        "params": {"width": w, "height": h, "steps": 22, "cfg_scale": 7.0, "sampler_name": "k_dpmpp_2m", "karras": True, "n": 1},
        "models": ["AlbedoBase XL 3.1", "AbsoluteReality", "ICBINP - I Can't Believe It's Not Photography", "Dreamshaper"],
        "nsfw": False,
        "censor_nsfw": True,
        "r2": True,
    }
    try:
        r = requests.post("https://stablehorde.net/api/v2/generate/async", headers=hdr, json=payload, timeout=15)
        if r.status_code != 202:
            return None
        jid = r.json().get("id")
        if not jid:
            return None
        t0 = time.time()
        while (time.time() - t0) < max_wait_s:
            time.sleep(4)
            st = requests.get(f"https://stablehorde.net/api/v2/generate/check/{jid}", timeout=10).json()
            if st.get("wait_time", 0) > max_wait_s * 2 and (time.time() - t0) > 12:
                return None  # Queue too deep right now; move cleanly to fallback
            if st.get("done"):
                res = requests.get(f"https://stablehorde.net/api/v2/generate/status/{jid}", timeout=15).json()
                gens = res.get("generations", [])
                if gens and str(gens[0].get("img", "")).startswith("http"):
                    ir = requests.get(gens[0]["img"], timeout=20)
                    if ir.status_code == 200 and len(ir.content) > 12000:
                        im = _strip_letterbox(Image.open(io.BytesIO(ir.content)).convert("RGB"))
                        out_path.parent.mkdir(parents=True, exist_ok=True)
                        im.save(out_path, "JPEG", quality=94)
                        print(f"[V40-IDEA1 AI-HORDE OK] {gens[0].get('model')} {im.size} -> {out_path.name}", flush=True)
                        return out_path
                return None
    except Exception:
        return None
    return None


def fetch_free_real_photo(
    topic_title: str,
    brand: str,
    out_path: Path,
) -> Optional[Path]:
    """Last-resort emergency real-photo fetcher (Pixabay -> Wikimedia -> NASA) ONLY if all 4 AI GPU tiers fail."""
    import requests

    stop = {
        "the", "and", "for", "that", "this", "with", "from", "into", "what", "when", "why",
        "how", "who", "was", "were", "are", "you", "your", "they", "their", "about", "after",
        "before", "during", "ever", "never", "still", "just", "only", "real", "true", "story",
        "shorts", "short", "part", "option", "versus", "vs", "choose", "pick", "decide",
    }
    words = [w.lower() for w in re.findall(r"[A-Za-z0-9]+", str(topic_title or "")) if len(w) > 2]
    kws = [w for w in words if w not in stop][:4]
    b = str(brand or "").lower()
    if not kws:
        kws = ["earth", "satellite", "night"] if "map" in b else (["city", "night", "3d"] if "block" in b else ["submarine", "cold", "war"])
    query = " ".join(kws)
    hdrs = {"User-Agent": "EmpireV40VisualEngine/1.0 (https://github.com/wailbouaicda2525-commits)"}

    pix_key = (os.environ.get("PIXABAY_API_KEY") or "").strip()
    if pix_key and not any(x in b for x in ("curtain", "unsealed", "history", "btc", "hu")):
        for q in (query, " ".join(kws[:2]), "earth space night" if "map" in b else "historic military bunker"):
            try:
                r = requests.get(
                    "https://pixabay.com/api/",
                    params={"key": pix_key, "q": q, "image_type": "photo", "safesearch": "true", "per_page": 8, "min_width": 900},
                    timeout=12,
                )
                if r.status_code == 200:
                    hits = r.json().get("hits") or []
                    for h in hits:
                        img_url = h.get("largeImageURL") or h.get("webformatURL")
                        if not img_url:
                            continue
                        ir = requests.get(img_url, timeout=15)
                        if ir.status_code == 200 and len(ir.content) > 20000:
                            im = Image.open(io.BytesIO(ir.content)).convert("RGB")
                            if im.width >= 600 and im.height >= 400:
                                out_path.parent.mkdir(parents=True, exist_ok=True)
                                im.save(out_path, "JPEG", quality=93)
                                print(f"[V40-IDEA1 PIXABAY FALLBACK] '{q}' -> {im.size}", flush=True)
                                return out_path
            except Exception:
                continue

    try:
        r = requests.get(
            "https://commons.wikimedia.org/w/api.php",
            params={"action": "query", "generator": "search", "gsrsearch": f"{query} filetype:bitmap", "gsrnamespace": 6, "gsrlimit": 8, "prop": "imageinfo", "iiprop": "url|size|mime", "iiurlwidth": 1600, "format": "json"},
            headers=hdrs,
            timeout=12,
        )
        if r.status_code == 200:
            pages = (r.json().get("query") or {}).get("pages") or {}
            for pg in pages.values():
                ii = (pg.get("imageinfo") or [{}])[0]
                if "jpeg" not in str(ii.get("mime", "")).lower() and "png" not in str(ii.get("mime", "")).lower():
                    continue
                img_url = ii.get("thumburl") or ii.get("url")
                if not img_url:
                    continue
                ir = requests.get(img_url, headers=hdrs, timeout=15)
                if ir.status_code == 200 and len(ir.content) > 25000:
                    im = Image.open(io.BytesIO(ir.content)).convert("RGB")
                    if im.width >= 600 and im.height >= 400:
                        out_path.parent.mkdir(parents=True, exist_ok=True)
                        im.save(out_path, "JPEG", quality=93)
                        print(f"[V40-IDEA1 WIKIMEDIA FALLBACK] '{query}' -> {im.size}", flush=True)
                        return out_path
    except Exception:
        pass
    return None


def generate_idea1_keyart_gemini(
    topic_title: str,
    brand: str,
    out_path: Path,
    seed_hint: int = 0,
    aspect: str = "16:9",
    allow_stock_fallback: bool = True,
) -> Optional[Path]:
    """
    UNIVERSAL V40 IDEA-1 CINEMATIC AI KEY-ART GENERATOR (5-TIER BULLETPROOF ENGINE):
      Tier 1: FLUX.1-merged (HuggingFace ZeroGPU — 100% FREE, zero API key, Hollywood 8K cutaway quality!)
      Tier 2: FLUX.1-schnell (Official Black Forest Labs ZeroGPU — 4.5s, 100% FREE!)
      Tier 3: Stable Diffusion 3.5 Large Turbo (Official Stability AI ZeroGPU — 100% FREE!)
      Tier 4: Google Gemini Imagen / Gemini Flash Image (if paid tier active on GEMINI_API_KEY)
      Tier 5: AI Horde free GPU cluster (if HF ZeroGPU IP quota is busy)
      Tier 6: Emergency real photo ONLY if allow_stock_fallback=True and all 5 AI tiers are offline.
    """
    import base64
    import requests

    out_p = Path(out_path)
    prompt = _build_idea1_cinematic_prompt(topic_title, brand, aspect=aspect)

    # TIERS 1-3: FREE FLUX.1-merged -> FLUX.1-schnell -> SD 3.5 Turbo (TRUE IDEA-1 CINEMATIC AI ART!)
    got = _generate_hf_gradio_flux(prompt, aspect=aspect, out_path=out_p, prefer_fast=True)
    if got:
        return got

    # TIER 4: Gemini / Imagen (if GEMINI_API_KEY supports paid image endpoints)
    api_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if api_key:
        for ep, payload in [
            (
                f"https://generativelanguage.googleapis.com/v1beta/models/imagen-3.0-generate-002:predict?key={api_key}",
                {"instances": [{"prompt": prompt}], "parameters": {"sampleCount": 1, "aspectRatio": aspect}},
            ),
            (
                f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-image:generateContent?key={api_key}",
                {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"responseModalities": ["IMAGE"]}},
            ),
        ]:
            try:
                r = requests.post(ep, json=payload, timeout=35)
                if r.status_code != 200:
                    continue
                j = r.json()
                b64 = None
                if "predictions" in j and j["predictions"]:
                    b64 = j["predictions"][0].get("bytesBase64Encoded")
                elif "candidates" in j:
                    for part in j["candidates"][0].get("content", {}).get("parts", []):
                        if "inlineData" in part:
                            b64 = part["inlineData"].get("data")
                            break
                if b64:
                    im = _strip_letterbox(Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGB"))
                    out_p.parent.mkdir(parents=True, exist_ok=True)
                    im.save(out_p, "JPEG", quality=94)
                    print(f"[V40-IDEA1 GEMINI AI ART OK] {im.size} -> {out_p.name}", flush=True)
                    return out_p
            except Exception:
                continue

    # TIER 5: Unlimited Free AI Horde GPU Cluster
    got = _generate_ai_horde_art(prompt, aspect=aspect, out_path=out_p, max_wait_s=95)
    if got:
        return got

    # TIER 6: Emergency stock fallback ONLY if allowed
    return fetch_free_real_photo(topic_title, brand, out_p) if allow_stock_fallback else None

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
    y_anchor: float = 0.28,
    x_anchor: float = 0.50,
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
        hero_c = _cover_resize(raw, PW, H, y_anchor=y_anchor, x_anchor=x_anchor)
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


# =====================================================================
# V41 CINEMATIC INSIDE-VIDEO AI SCENE ENGINE (FLUX.1-schnell / SD3.5 / FLUX.1-merged)
# Replaces dull static Wikipedia portraits & random stock photos INSIDE videos with
# bespoke, beat-matched 8K Netflix/Fern-grade cinematic scenes!
# =====================================================================
def _generate_custom_prompt_ai_scene(prompt: str, aspect: str, out_path: Path, prefer_fast: bool = True) -> Optional[Path]:
    """Generate one custom 8K cinematic scene via FREE Zero-Key FLUX.1 -> SD3.5 -> AI Horde."""
    out_p = Path(out_path)
    if out_p.exists() and out_p.stat().st_size > 15000:
        return out_p
    got = _generate_hf_gradio_flux(prompt, aspect=aspect, out_path=out_p, prefer_fast=prefer_fast)
    if got:
        return got
    got = _generate_ai_horde_art(prompt, aspect=aspect, out_path=out_p, max_wait_s=40)
    return got


def generate_v41_story_scenes(
    ev: dict,
    script: dict,
    out_dir: Path | str,
    vertical: bool = True,
    count: int = 3,
) -> list:
    """
    Generate 3 distinct, story-beat-matched 8K cinematic photorealistic plates for INSIDE BTC/HU videos:
      - Scene 0 (Act 0 Establishing / Cutaway): Wide architectural cutaway / dramatic twilight establishing shot
      - Scene 1 (Act 1 & Polaroid / Forensic): Tense inside-the-room thriller scene matched to headline/dossier
      - Scene 2 (Act 2 Dossier / Act 3 Split / Act 4 Climax): Dramatic high-stakes climax / consequence frame
    """
    od = Path(out_dir)
    od.mkdir(parents=True, exist_ok=True)
    aspect = "9:16" if vertical else "16:9"
    comp = "vertical 9:16 cinematic frame" if vertical else "wide 16:9 widescreen 35mm cinema frame"

    title = re.sub(r"[^A-Za-z0-9 ,:'\-]", " ", str(ev.get("title", "Secret History"))).strip()[:110]
    loc = re.sub(r"[^A-Za-z0-9 ,:'\-]", " ", str(ev.get("location", ""))).strip()[:60]
    year = str(ev.get("year", "")).strip()
    news_h = re.sub(r"[^A-Za-z0-9 ,:'\-]", " ", str(script.get("newspaper_headline", ""))).strip()[:85]
    forensic_h = re.sub(r"[^A-Za-z0-9 ,:'\-]", " ", str(script.get("forensic_header", ""))).strip()[:85]
    climax_h = re.sub(r"[^A-Za-z0-9 ,:'\-]", " ", f"{script.get('climax_stat_label', '')} {script.get('climax_stat_sub', '')}").strip()[:90]
    era = f"{year} historical era" if year else "20th century historical era"

    prompts = [
        (
            f"Ultra-detailed photorealistic 8K cinematic documentary establishing cutaway key art ({comp}): "
            f"dramatic scene of '{title}' in {loc} ({era}), atmospheric architectural cross-section or epic twilight vista, "
            "vivid deep teal shadows and glowing warm amber volumetric light shafts, National Geographic high-budget film still, "
            "full bleed edge-to-edge, NO black bars, NO letterbox, NO text, NO words, NO letters, NO watermark"
        ),
        (
            f"Ultra-detailed photorealistic 8K cinematic historical thriller interior scene ({comp}): "
            f"tense inside-the-room moment depicting '{news_h or forensic_h or title}' ({era}, {loc}), "
            "dimly lit secret command room, bunker, or covert intelligence scene illuminated by glowing warm amber desk lamps, "
            "dramatic radar or tactical map glow, volumetric dust motes, razor-sharp 35mm lens depth of field, "
            "full bleed edge-to-edge, NO black bars, NO letterbox, NO text, NO words, NO letters, NO watermark"
        ),
        (
            f"Ultra-detailed photorealistic 8K cinematic dramatic climax scene ({comp}): "
            f"high-stakes turning point of '{title}' — '{climax_h or title}' ({era}, {loc}), "
            "intense searchlights cutting through mist or stormy twilight horizon, dramatic crimson and blazing golden contrast, "
            "epic Hollywood documentary finale still, ultra-crisp hyper-real photography, "
            "full bleed edge-to-edge, NO black bars, NO letterbox, NO text, NO words, NO letters, NO watermark"
        ),
        (
            f"Ultra-detailed photorealistic 8K macro forensic archive photograph ({comp}): "
            f"aged classified intelligence table with weathered brass compass, vintage dossier folder, and period artifacts "
            f"connected to '{title}' ({era}, {loc}), warm tungsten side-lighting, shallow 85mm depth of field, "
            "full bleed edge-to-edge, NO black bars, NO letterbox, NO text, NO words, NO letters, NO watermark"
        ),
        (
            f"Ultra-detailed photorealistic 8K cinematic night turning-point exterior ({comp}): "
            f"atmospheric storm-lit historical location in {loc} during '{title}' ({era}), "
            "rain-slicked reflections, distant searchlights and volumetric mist, museum documentary 35mm film realism, "
            "full bleed edge-to-edge, NO black bars, NO letterbox, NO text, NO words, NO letters, NO watermark"
        ),
    ]

    results = []
    for i in range(min(count, len(prompts))):
        out_p = od / f"v41_scene_{i}.jpg"
        got = _generate_custom_prompt_ai_scene(prompts[i], aspect=aspect, out_path=out_p, prefer_fast=True)
        if got and Path(got).exists():
            results.append(str(got))
    print(f"[V41 INSIDE-VIDEO ENGINE] Generated {len(results)}/{count} custom 8K FLUX.1 story scenes ({aspect})!", flush=True)
    return results


def generate_v41_chapter_hero_scenes(
    dossier: dict,
    chapters: list,
    out_dir: Path | str,
    max_unique: int = 5,
) -> list:
    """
    Pre-generate up to `max_unique` bespoke 16:9 8K FLUX.1-schnell chapter hero scenes for Long-Form docs
    BEFORE spawning parallel chapter workers (keeps total ZeroGPU time ~20-25s safely under 60s budget!).
    """
    od = Path(out_dir)
    od.mkdir(parents=True, exist_ok=True)
    title = re.sub(r"[^A-Za-z0-9 ,:'\-]", " ", str(dossier.get("title", "Documentary"))).strip()[:100]
    loc = re.sub(r"[^A-Za-z0-9 ,:'\-]", " ", str(dossier.get("location", ""))).strip()[:50]
    year = str(dossier.get("year", "")).strip()

    total = len(chapters)
    step = max(1, total // max(1, max_unique))
    selected_indices = list(range(0, total, step))[:max_unique]

    unique_paths = []
    for k, ci in enumerate(selected_indices):
        ch = chapters[ci]
        ct = re.sub(r"[^A-Za-z0-9 ,:'\-]", " ", str(ch.get("chapter_title", ""))).strip()[:90]
        c_snip = re.sub(r"[^A-Za-z0-9 ,:'\-]", " ", str(ch.get("narration", ""))).strip()[:120]
        style_var = [
            "dramatic architectural cross-section cutaway with warm glowing interior",
            "tense covert twilight espionage establishing shot with volumetric floodlights",
            "dramatic inside-the-war-room tactical briefing scene bathed in amber lamp light",
            "sweeping aerial cinematic landscape at golden storm hour with crisp volumetric clouds",
            "high-tension nocturnal climax scene with crimson emergency lighting and deep teal shadows",
        ][k % 5]
        prompt = (
            f"Ultra-detailed photorealistic 8K widescreen 16:9 historical documentary cinema still: "
            f"'{title}' — Chapter '{ct}' ({year}, {loc}), depicting {c_snip}. "
            f"Visual style: {style_var}. National Geographic / Netflix high-budget documentary cinematography, "
            "full bleed edge-to-edge, NO black bars, NO letterbox, NO text, NO words, NO letters, NO watermark"
        )
        out_p = od / f"v41_ch_hero_{k:02d}.jpg"
        got = _generate_custom_prompt_ai_scene(prompt, aspect="16:9", out_path=out_p, prefer_fast=True)
        if got and Path(got).exists():
            unique_paths.append(str(got))

    print(f"[V41 LONG-FORM ENGINE] Generated {len(unique_paths)}/{len(selected_indices)} bespoke 16:9 8K FLUX.1 chapter scenes!", flush=True)
    return unique_paths


def generate_v41_lms_disaster_scenes(
    sc: dict,
    out_dir: Path | str,
    vertical: bool = True,
    count: int = 3,
) -> list:
    """
    Generate 3 bespoke 8K FLUX.1 photorealistic real-world impact/disaster scenes for INSIDE Last Map Standing
    videos (both Tilted Polaroid evidence cards AND full-screen 2.2s-2.8s cinematic B-Roll cutaways!).
    """
    od = Path(out_dir)
    od.mkdir(parents=True, exist_ok=True)
    aspect = "9:16" if vertical else "16:9"
    comp = "vertical 9:16 dramatic frame" if vertical else "wide 16:9 widescreen cinema frame"

    title = re.sub(r"[^A-Za-z0-9 ,:'\-]", " ", str(sc.get("title", "Global Crisis"))).strip()[:110]
    elim = re.sub(r"[^A-Za-z0-9 ,:'\-]", " ", str(sc.get("elim_tag", "collapse"))).strip()[:50]
    arena = re.sub(r"[^A-Za-z0-9 ,:'\-]", " ", str(sc.get("arena", "world"))).strip()[:40]

    prompts = [
        (
            f"Ultra-detailed photorealistic 8K cinematic disaster documentary still ({comp}): "
            f"Day 1 shockwave of '{title}' ({elim}, {arena}) hitting a major modern metropolis at twilight — "
            "dramatic aerial skyline view with darkened skyscrapers, glowing red taillights snaking across bridges, "
            "volumetric mist and emergency beacons, vivid teal and amber contrast, National Geographic realism, "
            "full bleed edge-to-edge, NO black bars, NO letterbox, NO text, NO words, NO letters, NO watermark"
        ),
        (
            f"Ultra-detailed photorealistic 8K cinematic documentary still ({comp}): "
            f"Day 30 infrastructure collapse during '{title}' ({elim}, {arena}) — "
            "massive silent shipping port, stalled highways, or shuttered industrial energy grid under brooding storm clouds "
            "pierced by dramatic golden sunset rays, crisp 35mm documentary photography, hyper-real textures, "
            "full bleed edge-to-edge, NO black bars, NO letterbox, NO text, NO words, NO letters, NO watermark"
        ),
        (
            f"Ultra-detailed photorealistic 8K cinematic documentary still ({comp}): "
            f"Day 365 last surviving stronghold during '{title}' ({arena}) — "
            "resilient modern town and glowing hydroelectric dam or sunlit green valley illuminated by warm golden power grids "
            "standing brightly against dark surrounding mountains at dusk, inspiring high-budget cinema photography, "
            "full bleed edge-to-edge, NO black bars, NO letterbox, NO text, NO words, NO letters, NO watermark"
        ),
    ]

    results = []
    for i in range(min(count, len(prompts))):
        out_p = od / f"v41_lms_impact_{i}.jpg"
        got = _generate_custom_prompt_ai_scene(prompts[i], aspect=aspect, out_path=out_p, prefer_fast=True)
        if got and Path(got).exists():
            results.append(str(got))
    print(f"[V41 LMS INSIDE-VIDEO] Generated {len(results)}/{count} custom 8K FLUX.1 disaster cutaways ({aspect})!", flush=True)
    return results

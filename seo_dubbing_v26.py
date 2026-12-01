"""seo_dubbing_v26.py — 8-language SEO, subtitles and DUBBED audio for every Short.

English stays the ORIGINAL and DEFAULT language (owner rule). Everything here is ADDED
on top of the English master (eight total languages):

  1. SEO      — localized high-CTR title, description, hashtags and tags per language,
                pushed through YouTube's `localizations` API.
  2. SUBTITLES— translated SRT built from the English word timings, pushed through
                YouTube's `captions` API (real translated captions, not auto-translate).
  3. DUBBING  — a neural voice per language reads the translated narration, time-fitted to
                the English take, mixed over the SAME cinematic bed, and muxed with the
                original video stream (`-c:v copy`, so no re-render cost).

YouTube's public Data API cannot upload multi-language AUDIO TRACKS (Studio-only feature),
so the dubbed tracks are also written as `<lang>.mp3` + `<lang>.srt` + `dub_<lang>.mp4`
and packaged for one-click upload in YouTube Studio → Subtitles → Add language → Audio.

Everything degrades safely: no API key, no network, or a failed language never blocks the
English publish.

Offline self-check:  .venv/bin/python seo_dubbing_v26.py --offline
"""
from __future__ import annotations

import json
import math
import os
import re
import subprocess
from pathlib import Path
from typing import Optional

def _resolve_ffmpeg() -> str:
    import shutil
    env = os.environ.get("FFMPEG_BIN")
    if env:
        return env
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return shutil.which("ffmpeg") or "ffmpeg"


FFMPEG = _resolve_ffmpeg()
FFPROBE = os.environ.get("FFPROBE_BIN", "ffprobe")

# ------------------------------------------------------------------------------------
# The 7 localized languages (English remains the master). Chosen for war-history reach AND RPM: Latin America + Brazil,
# France, Germany, the Arab world, Russia, India and Indonesia. Swap any code in
# channel_config.json -> seo_dubbing.languages (voices follow automatically).
# ------------------------------------------------------------------------------------
LANGUAGES = {
    "fr": {"name": "French", "native": "Français", "voice": "fr-FR-HenriNeural", "fallback": "fr-CA-ThierryNeural", "yt": "fr"},
    "es": {"name": "Spanish", "native": "Español", "voice": "es-ES-AlvaroNeural", "fallback": "es-MX-JorgeNeural", "yt": "es"},
    "de": {"name": "German", "native": "Deutsch", "voice": "de-DE-ConradNeural", "fallback": "de-AT-JonasNeural", "yt": "de"},
    "pt": {"name": "Portuguese", "native": "Português", "voice": "pt-BR-AntonioNeural", "fallback": "pt-PT-DuarteNeural", "yt": "pt-BR"},
    "it": {"name": "Italian", "native": "Italiano", "voice": "it-IT-DiegoNeural", "fallback": "it-IT-GiuseppeNeural", "yt": "it"},
    "ar": {"name": "Arabic", "native": "العربية", "voice": "ar-SA-HamedNeural", "fallback": "ar-EG-ShakirNeural", "yt": "ar"},
    "ru": {"name": "Russian", "native": "Русский", "voice": "ru-RU-DmitryNeural", "fallback": "ru-RU-SvetlanaNeural", "yt": "ru"},
}
TARGET_LANGS = tuple(LANGUAGES)          # seven dubbed languages + English master = eight total
ORIGINAL_LANGUAGE = "en"

TITLE_MAX = 92          # leaves room for " #Shorts" inside YouTube's 100-char limit
DESC_MAX = 380
TAGS_MAX = 12
ATEMPO_MIN, ATEMPO_MAX = 0.80, 1.25      # never warp a dub more than this
TTS_ATTEMPTS = 4                         # retries + a fallback voice per language
BATCH_PAUSE_S = 1.5                      # pacing between translation batches
LANG_RETRIES = 2                         # individual retries for a lost language


# ------------------------------------------------------------------ small utilities
def _probe_duration(path: str | Path) -> float:
    """ffprobe when present; otherwise parse ffmpeg's stderr (imageio ships no ffprobe)."""
    try:
        out = subprocess.check_output([
            FFPROBE, "-v", "error", "-show_entries", "format=duration",
            "-of", "default=nw=1:nk=1", str(path)], text=True, stderr=subprocess.DEVNULL).strip()
        return float(out)
    except Exception:
        pass
    try:
        err = subprocess.run([FFMPEG, "-hide_banner", "-i", str(path)],
                             capture_output=True, text=True).stderr
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.?\d*)", err)
        if m:
            h, mn, sc = m.groups()
            return int(h) * 3600 + int(mn) * 60 + float(sc)
    except Exception:
        pass
    return 0.0


def atempo_for(source_dur: float, target_dur: float) -> float:
    """Tempo factor that fits a dubbed take into the English slot, safely clamped."""
    if source_dur <= 0 or target_dur <= 0:
        return 1.0
    return max(ATEMPO_MIN, min(ATEMPO_MAX, source_dur / target_dur))


def ffmpeg_atempo_chain(factor: float) -> str:
    """ffmpeg's atempo only accepts 0.5..2 per instance; chain for anything outside."""
    f = max(0.25, min(4.0, float(factor)))
    parts = []
    while f > 2.0:
        parts.append("atempo=2.0")
        f /= 2.0
    while f < 0.5:
        parts.append("atempo=0.5")
        f /= 0.5
    parts.append(f"atempo={f:.4f}")
    return ",".join(parts)


def _srt_time(t: float) -> str:
    t = max(0.0, float(t))
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def build_srt(segments: list, total_dur: float = 0.0) -> str:
    """segments = [{"start": s, "end": e, "text": "..."}] -> valid SRT, monotonic, clamped."""
    out, last_end = [], 0.0
    for i, seg in enumerate(segments, 1):
        text = re.sub(r"\s+", " ", str(seg.get("text", "")).strip())
        if not text:
            continue
        start = max(last_end, float(seg.get("start", 0.0)))
        end = float(seg.get("end", start + 2.0))
        if total_dur > 0:
            start = min(start, max(0.0, total_dur - 0.15))
            end = min(end, total_dur)
        if end <= start:
            end = start + 0.4
        out.append(f"{len(out) + 1}\n{_srt_time(start)} --> {_srt_time(end)}\n{text}\n")
        last_end = end
    return "\n".join(out)


def segments_from_words(words: list, translated_text: str, speech_off: float = 0.45,
                        max_chars: int = 42) -> list:
    """Carry the ENGLISH word timings onto the translated narration.

    The dub is time-fitted to the English take, so proportional character mapping keeps
    subtitles in sync without needing a second forced-alignment pass."""
    if not words:
        return [{"start": speech_off, "end": speech_off + 6.0, "text": translated_text}]
    t0 = speech_off + float(words[0].get("s", 0.0))
    t1 = speech_off + float(words[-1].get("e", words[-1].get("s", 0.0) + 0.3))
    span = max(0.8, t1 - t0)
    # split the translation into caption-sized chunks on sentence/space boundaries
    chunks, cur = [], ""
    for token in re.split(r"(\s+)", translated_text.strip()):
        if len(cur) + len(token) > max_chars and cur.strip():
            chunks.append(cur.strip())
            cur = ""
        cur += token
    if cur.strip():
        chunks.append(cur.strip())
    if not chunks:
        return []
    weights = [max(1, len(c)) for c in chunks]
    total = sum(weights)
    segs, cur_t = [], t0
    for c, w in zip(chunks, weights):
        dur = span * (w / total)
        segs.append({"start": round(cur_t, 3), "end": round(cur_t + dur * 0.97, 3), "text": c})
        cur_t += dur
    return segs


# ------------------------------------------------------------------------ translation
def _llm_json(prompt: str, system: str, groq_key: str = "", gemini_key: str = "") -> Optional[dict]:
    """Groq first, Gemini fallback — same providers the scriptwriter already uses."""
    from yt_multilang_seo import _extract_json_block
    gk = (groq_key or os.environ.get("GROQ_API_KEY") or "").strip()
    if gk:
        try:
            import requests
            r = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {gk}", "Content-Type": "application/json"},
                json={"model": os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b"),
                      "messages": [{"role": "system", "content": system},
                                   {"role": "user", "content": prompt}],
                      "temperature": 0.5, "max_tokens": 8000},
                timeout=150)
            if r.status_code < 400:
                raw = r.json()["choices"][0]["message"]["content"]
                got = _extract_json_block(raw)
                if got:
                    return got
                print(f"[SEO-DUB] Groq returned {len(raw)} chars but no valid JSON "
                      f"(finish={r.json()['choices'][0].get('finish_reason')})", flush=True)
            else:
                print(f"[SEO-DUB] Groq HTTP {r.status_code}: {r.text[:180]}", flush=True)
        except Exception as e:
            print(f"[SEO-DUB] Groq warn: {e}", flush=True)
    gmk = (gemini_key or os.environ.get("GEMINI_API_KEY") or "").strip()
    if gmk:
        try:
            import requests
            model = os.environ.get("GEMINI_MODEL", "gemini-2.0-flash")
            r = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={gmk}",
                headers={"Content-Type": "application/json"},
                json={"contents": [{"parts": [{"text": system + "\n\n" + prompt}]}],
                      "generationConfig": {"temperature": 0.5, "maxOutputTokens": 8000}},
                timeout=150)
            if r.status_code < 400:
                raw = r.json()["candidates"][0]["content"]["parts"][0]["text"]
                got = _extract_json_block(raw)
                if got:
                    return got
        except Exception as e:
            print(f"[SEO-DUB] Gemini warn: {e}", flush=True)
    return None


MILITARY_GLOSSARY = {
    "ar": {"cruiser": "طراد", "destroyer": "مدمرة", "battleship": "سفينة حربية",
           "aircraft carrier": "حاملة طائرات", "submarine": "غواصة", "siege": "حصار",
           "cavalry": "سلاح الفرسان", "infantry": "مشاة", "artillery": "مدفعية"},
    "fr": {"cruiser": "croiseur", "destroyer": "destroyer", "battleship": "cuirassé",
           "aircraft carrier": "porte-avions", "submarine": "sous-marin", "siege": "siège"},
    "ru": {"cruiser": "крейсер", "destroyer": "эсминец", "battleship": "линкор",
           "aircraft carrier": "авианосец", "submarine": "подводная лодка", "siege": "осада"},
    "hi": {"cruiser": "क्रूज़र", "destroyer": "विध्वंसक", "battleship": "युद्धपोत",
           "aircraft carrier": "विमानवाहक पोत", "submarine": "पनडुब्बी", "siege": "घेराबंदी"},
    "id": {"cruiser": "kapal penjelajah", "destroyer": "kapal perusak",
           "battleship": "kapal tempur", "aircraft carrier": "kapal induk",
           "submarine": "kapal selam", "siege": "pengepungan"},
    "es": {"cruiser": "crucero", "destroyer": "destructor", "battleship": "acorazado",
           "aircraft carrier": "portaaviones", "submarine": "submarino", "siege": "sitio"},
    "pt": {"cruiser": "cruzador", "destroyer": "contratorpedeiro", "battleship": "encouraçado",
           "aircraft carrier": "porta-aviões", "submarine": "submarino", "siege": "cerco"},
    "de": {"cruiser": "Kreuzer", "destroyer": "Zerstörer", "battleship": "Schlachtschiff",
           "aircraft carrier": "Flugzeugträger", "submarine": "U-Boot", "siege": "Belagerung"},
}

SEO_SYSTEM = (
    "You are an elite international YouTube growth strategist, military-history translator "
    "and dubbing adapter. You localise, you do not transliterate. Keep every historical fact, "
    "date, number, place name and casualty figure EXACTLY as in the English source. "
    "Use CORRECT military and naval terminology in the target language — never translate a "
    "ship class or weapon with a everyday homophone (a 'cruiser' is a warship, not a flood, "
    "not a car). When unsure, keep the standard English term rather than inventing one."
)


def seo_prompt(title: str, description: str, narration: str, langs: tuple) -> str:
    spec = "\n".join(f'  "{c}" = {LANGUAGES[c]["name"]} ({LANGUAGES[c]["native"]})' for c in langs)
    return (
        f"ENGLISH TITLE: {title}\n"
        f"ENGLISH DESCRIPTION: {description[:700]}\n"
        f"ENGLISH NARRATION: {narration}\n\n"
        f"TARGET LANGUAGES:\n{spec}\n\n"
        "For EVERY language return:\n"
        f'  "title": magnetic, natural high-CTR YouTube title, <= {TITLE_MAX} characters, keep "#Shorts"\n'
        f'  "description": 2-4 punchy sentences + 3 localized hashtags, <= {DESC_MAX} characters\n'
        f'  "tags": {TAGS_MAX} localized search keywords (war history, battle name, era, country)\n'
        '  "narration": a DUB-READY adaptation of the English narration — same facts, same length\n'
        "     in spoken time, natural spoken rhythm, no stage directions, no brackets, no emoji.\n\n"
        + "".join(
            f"\nTERMINOLOGY for {c}: "
            + "; ".join(f"{en} = {loc}" for en, loc in MILITARY_GLOSSARY[c].items())
            for c in langs if c in MILITARY_GLOSSARY)
        + "\n\nRules: never use < or >. Keep the brand name (Behind The Curtain) intact. Keep dates and\n"
        "numbers identical. The narration must be speakable in the same number of seconds as\n"
        "the English one. Return ONLY valid JSON keyed by language code."
    )


def translate_all(title: str, description: str, narration: str, langs: tuple = TARGET_LANGS,
                  groq_key: str = "", gemini_key: str = "", batch_size: int = 2) -> dict:
    """Return {lang: {title, description, tags, narration}} — clipped to the SEO limits.

    Translated in SMALL BATCHES: asking for 8 full narrations in one response truncates the
    JSON and loses every language. Two languages per call keeps each answer well inside the
    token budget, and any language still missing gets one individual retry."""
    data: dict = {}
    batches = [tuple(langs[i:i + batch_size]) for i in range(0, len(langs), batch_size)]
    import time as _time
    for bi, group in enumerate(batches):
        if bi:
            _time.sleep(BATCH_PAUSE_S)      # stay clear of provider rate limits
        got = _llm_json(seo_prompt(title, description, narration, group), SEO_SYSTEM,
                        groq_key=groq_key, gemini_key=gemini_key) or {}
        if isinstance(got, dict):
            data.update({k: v for k, v in got.items() if k in group})
        print(f"[SEO] batch {'+'.join(group)} -> {sum(1 for c in group if data.get(c))}/{len(group)}",
              flush=True)
    missing = tuple(c for c in langs if not data.get(c))
    for c in missing:
        for attempt in range(LANG_RETRIES):
            _time.sleep(BATCH_PAUSE_S)
            # second attempt goes straight to the fallback provider
            gk = "" if attempt else groq_key
            got = _llm_json(seo_prompt(title, description, narration, (c,)), SEO_SYSTEM,
                            groq_key=gk, gemini_key=gemini_key) or {}
            if isinstance(got, dict) and got.get(c):
                data[c] = got[c]
                print(f"[SEO] retry {c} (attempt {attempt + 1}) -> ok", flush=True)
                break
            print(f"[SEO] retry {c} (attempt {attempt + 1}) -> still missing", flush=True)
    out = {}
    for c in langs:
        row = data.get(c) or {}
        if not isinstance(row, dict):
            continue
        t = re.sub(r"\s+", " ", str(row.get("title", "")).replace("<", "(").replace(">", ")")).strip()
        d = str(row.get("description", "")).replace("<", "(").replace(">", ")").strip()
        nar = re.sub(r"\s+", " ", str(row.get("narration", ""))).strip()
        tags = [str(x).strip() for x in (row.get("tags") or []) if str(x).strip()][:TAGS_MAX]
        if not (t and nar):
            continue
        if len(t) > TITLE_MAX:
            t = t[:TITLE_MAX - 1].rsplit(" ", 1)[0]
        if len(d) > DESC_MAX:
            d = d[:DESC_MAX - 1].rsplit(" ", 1)[0]
        source_urls = list(dict.fromkeys(re.findall(r"https?://\S+", description)))[:4]
        if source_urls and not any(url in d for url in source_urls):
            tail = " " + " ".join(source_urls)
            d = d[:max(0, DESC_MAX - len(tail))].rstrip() + tail
        out[c] = {"title": t, "description": d, "tags": tags, "narration": nar,
                  "language": c, "youtube_language": LANGUAGES[c]["yt"],
                  "voice": LANGUAGES[c]["voice"]}
    return out


# --------------------------------------------------------------------------- dubbing
def dub_language(lang: str, narration: str, work_dir: str | Path, english_voice_dur: float,
                 total_dur: float, speech_off: float = 0.45, seed: int = 42,
                 master_mp4: Optional[str] = None, mix_bed: bool = True,
                 mux_mp4: bool = False) -> dict:
    """Synthesize, time-fit, mix and mux one language. Never raises."""
    from voice_engine_v15 import synthesize_voice_v15, mix_cinema_audio_v15
    work = Path(work_dir)
    dub_dir = work / "dubbing"
    dub_dir.mkdir(parents=True, exist_ok=True)
    meta = LANGUAGES[lang]
    raw_mp3 = dub_dir / f"{lang}_raw.mp3"
    fit_mp3 = dub_dir / f"{lang}.mp3"
    out = {"language": lang, "youtube_language": meta["yt"], "name": meta["name"],
           "voice": meta["voice"], "ok": False}
    try:
        # edge-tts occasionally drops the websocket (close code 1006). Retry with backoff,
        # then fall back to a second neural voice for the same language.
        import time as _time
        voices = [meta["voice"]] + ([meta["fallback"]] if meta.get("fallback") else [])
        last_err = None
        for attempt in range(TTS_ATTEMPTS):
            voice = voices[attempt % len(voices)]
            try:
                _, words = synthesize_voice_v15(narration, str(raw_mp3), voice=voice,
                                                rate="+2%", pitch="-2Hz")
                if _probe_duration(raw_mp3) > 0.5:
                    out["voice"] = voice
                    out["tts_attempts"] = attempt + 1
                    break
                last_err = "empty audio"
            except Exception as e:
                last_err = str(e)[:160]
                print(f"[DUB {lang}] attempt {attempt + 1}/{TTS_ATTEMPTS} ({voice}) failed: "
                      f"{last_err}", flush=True)
            _time.sleep(min(8, 2 ** attempt))
        else:
            raise RuntimeError(f"all {TTS_ATTEMPTS} TTS attempts failed: {last_err}")
        src = _probe_duration(raw_mp3)
        factor = atempo_for(src, max(0.5, english_voice_dur))
        subprocess.run([FFMPEG, "-y", "-v", "error", "-i", str(raw_mp3),
                        "-filter:a", ffmpeg_atempo_chain(factor),
                        "-ar", "48000", "-ac", "1", str(fit_mp3)], check=True)
        fitted = _probe_duration(fit_mp3)
        out.update({"source_seconds": round(src, 2), "fitted_seconds": round(fitted, 2),
                    "atempo": round(factor, 4), "mp3": str(fit_mp3)})

        if mix_bed:
            m4a = dub_dir / f"{lang}_mix.m4a"
            mix_cinema_audio_v15(str(fit_mp3), total_dur, speech_off, str(m4a), seed=seed)
            out["mix_m4a"] = str(m4a)
            audio_for_mux = str(m4a)
        else:
            audio_for_mux = str(fit_mp3)

        if mux_mp4 and master_mp4 and Path(master_mp4).exists():
            dub_mp4 = dub_dir / f"dub_{lang}.mp4"
            subprocess.run([FFMPEG, "-y", "-v", "error", "-i", str(master_mp4),
                            "-i", audio_for_mux, "-map", "0:v:0", "-map", "1:a:0",
                            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
                            "-shortest", "-movflags", "+faststart", str(dub_mp4)], check=True)
            out["mp4"] = str(dub_mp4)
        out["ok"] = True
        print(f"[DUB {lang}] {meta['name']} | {out.get('fitted_seconds')}s "
              f"(atempo {out.get('atempo')}) | {'muxed' if out.get('mp4') else 'audio only'}", flush=True)
    except Exception as e:
        out["error"] = str(e)[:220]
        print(f"[DUB {lang}] skipped safely: {e}", flush=True)
    return out


# ------------------------------------------------------------------ YouTube delivery
def push_localizations(yt, video_id: str, localized: dict) -> list:
    """Add localized title/description for all languages. English stays the default."""
    if not localized:
        return []
    resp = yt.videos().list(part="snippet,localizations,status", id=video_id).execute()
    items = resp.get("items") or []
    if not items:
        return []
    vid = items[0]
    snip = dict(vid.get("snippet") or {})
    locs = dict(vid.get("localizations") or {})
    for code, row in localized.items():
        yt_code = LANGUAGES[code]["yt"]
        locs[yt_code] = {"title": row["title"][:100], "description": row["description"][:4900]}
    snip["defaultLanguage"] = ORIGINAL_LANGUAGE
    snip["defaultAudioLanguage"] = ORIGINAL_LANGUAGE
    snip["categoryId"] = snip.get("categoryId", "27")
    body = {"id": video_id, "snippet": snip, "localizations": locs}
    if vid.get("status"):
        body["status"] = vid["status"]
        body["status"].pop("uploadStatus", None)
    yt.videos().update(part="snippet,localizations,status", body=body).execute()
    print(f"[SEO] localizations pushed: {', '.join(sorted(locs))} (default stays en)", flush=True)
    return sorted(locs)


def push_captions(yt, video_id: str, srt_paths: dict) -> list:
    """Upload translated SRT tracks through the captions API (force-ssl scope)."""
    done = []
    for code, path in srt_paths.items():
        try:
            from googleapiclient.http import MediaFileUpload
            yt.captions().insert(
                part="snippet", sync=False,
                body={"snippet": {"videoId": video_id, "language": LANGUAGES[code]["yt"],
                                  "name": LANGUAGES[code]["native"], "isDraft": False}},
                media_body=MediaFileUpload(str(path), mimetype="application/x-subrip")).execute()
            done.append(code)
            print(f"[SUBTITLES {code}] uploaded {LANGUAGES[code]['native']}", flush=True)
        except Exception as e:
            print(f"[SUBTITLES {code}] skipped safely: {str(e)[:180]}", flush=True)
    return done


# ----------------------------------------------------------------------- entry point
def run_seo_dubbing(script: dict, ev: dict, work_dir: str | Path, master_mp4: str,
                    english_voice_dur: float, total_dur: float, words: list,
                    speech_off: float = 0.45, video_id: Optional[str] = None,
                    langs: tuple = TARGET_LANGS, enabled: bool = True,
                    do_dub: bool = True, do_captions: bool = True,
                    mux_mp4: bool = False) -> dict:
    """Full 8-language pass. Returns a manifest; never raises into the publish path."""
    work = Path(work_dir)
    dub_dir = work / "dubbing"
    dub_dir.mkdir(parents=True, exist_ok=True)
    manifest = {"original_language": ORIGINAL_LANGUAGE, "languages": list(langs),
                "video_id": video_id, "enabled": bool(enabled),
                "seo": {}, "subtitles": {}, "dubs": {}, "pushed_localizations": [],
                "pushed_captions": [], "studio_upload_required": True,
                "note": ("YouTube's public API cannot attach multi-language audio tracks. "
                         "Upload dubbing/<lang>.mp3 in Studio → Subtitles → Add language → Audio.")}
    if not enabled:
        manifest["skipped"] = "disabled in config"
        (dub_dir / "dub_manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False),
                                                   encoding="utf-8")
        return manifest

    title = script.get("title", "")
    narration = script.get("narration", "")
    desc = str(ev.get("description") or f"{title}\n{ev.get('display_date', '')} • {ev.get('location', '')}")
    localized = translate_all(title, desc, narration, langs)
    manifest["seo"] = {k: {"title": v["title"], "description": v["description"], "tags": v["tags"]}
                       for k, v in localized.items()}
    print(f"[SEO] translated {len(localized)}/{len(langs)} languages", flush=True)

    for code, row in localized.items():
        segs = segments_from_words(words, row["narration"], speech_off=speech_off)
        srt = build_srt(segs, total_dur=total_dur)
        p = dub_dir / f"{code}.srt"
        p.write_text(srt, encoding="utf-8")
        manifest["subtitles"][code] = str(p)
        if do_dub:
            manifest["dubs"][code] = dub_language(
                code, row["narration"], work, english_voice_dur, total_dur,
                speech_off=speech_off, master_mp4=master_mp4, mux_mp4=mux_mp4)

    if video_id:
        try:
            from uploader_v15 import get_youtube_service   # same OAuth client as the upload
            yt = get_youtube_service()
        except Exception as e:
            print(f"[SEO-DUB] YouTube client unavailable: {str(e)[:160]}", flush=True)
            yt = None
        if yt is not None:
            try:
                manifest["pushed_localizations"] = push_localizations(yt, video_id, localized)
            except Exception as e:
                print(f"[SEO] localization push skipped: {str(e)[:180]}", flush=True)
            if do_captions:
                manifest["pushed_captions"] = push_captions(yt, video_id, manifest["subtitles"])

    (dub_dir / "dub_manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False),
                                               encoding="utf-8")
    ok_dubs = sum(1 for d in manifest["dubs"].values() if d.get("ok"))
    print(f"[SEO-DUB] done: {len(localized)} SEO languages, {len(manifest['subtitles'])} subtitle "
          f"tracks, {ok_dubs} dubbed audio tracks", flush=True)
    return manifest


def package(work_dir: str | Path, out_zip: Optional[str] = None) -> Optional[str]:
    """Zip the dubbing folder for Drive / artifact delivery."""
    import shutil
    dub = Path(work_dir) / "dubbing"
    if not dub.exists():
        return None
    target = out_zip or str(Path(work_dir) / "dubbing_8_languages")
    return shutil.make_archive(target, "zip", root_dir=str(dub))


def report() -> dict:
    return {"original_language": ORIGINAL_LANGUAGE, "language_count": len(TARGET_LANGS) + 1,
            "dub_language_count": len(TARGET_LANGS),
            "languages": {c: {"name": m["name"], "native": m["native"], "voice": m["voice"],
                              "youtube": m["yt"]} for c, m in LANGUAGES.items()},
            "title_max": TITLE_MAX, "description_max": DESC_MAX, "tags_max": TAGS_MAX,
            "atempo_bounds": [ATEMPO_MIN, ATEMPO_MAX],
            "seo_api": "videos.update localizations",
            "subtitles_api": "captions.insert",
            "audio_tracks_api": "not available publicly — Studio upload, package provided"}


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, ensure_ascii=False))
    demo_words = [{"w": "In", "s": 0.0, "e": 0.2}, {"w": "1796", "s": 0.2, "e": 0.7},
                  {"w": "the", "s": 0.7, "e": 0.9}, {"w": "fleet", "s": 0.9, "e": 1.3},
                  {"w": "sailed.", "s": 1.3, "e": 2.0}]
    segs = segments_from_words(demo_words, "En 1796, la flota zarpó hacia el norte.")
    print("\n--- sample SRT (es) ---")
    print(build_srt(segs, total_dur=45.0))
    print("atempo 12.4s -> 9.8s:", atempo_for(12.4, 9.8), ffmpeg_atempo_chain(atempo_for(12.4, 9.8)))

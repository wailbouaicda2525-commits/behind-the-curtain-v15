"""Translate BTC Shorts metadata/captions and prepare voice tracks for YouTube Studio."""
from __future__ import annotations

import asyncio
import json
import os
import re
from pathlib import Path

import edge_tts
import requests

# English is the master language; the following seven make eight languages total.
LANGUAGES = {
    "fr": ("French", "fr-FR-HenriNeural"),
    "es": ("Spanish", "es-ES-AlvaroNeural"),
    "de": ("German", "de-DE-ConradNeural"),
    "pt": ("Portuguese", "pt-BR-AntonioNeural"),
    "it": ("Italian", "it-IT-DiegoNeural"),
    "ar": ("Modern Standard Arabic", "ar-SA-HamedNeural"),
    "ru": ("Russian", "ru-RU-DmitryNeural"),
}
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


def translate_story(title: str, description: str, narration: str, api_key: str | None = None) -> dict:
    key = (api_key or os.environ.get("GROQ_API_KEY") or "").strip()
    if not key:
        raise RuntimeError("GROQ_API_KEY missing; refusing to publish incomplete translations")
    requested = ", ".join(f'{code}={name}' for code, (name, _) in LANGUAGES.items())
    prompt = f'''Translate this historical short faithfully into each requested language, preserving every fact and uncertainty. Do not add facts. Keep the title compelling and SEO-natural, descriptions concise and retain URLs/hashtags. Translate the FULL narration faithfully, not a summary. Return ONLY JSON with keys for all languages; each value has title, description, narration.
Languages: {requested}
English title: {title}
English description: {description}
English narration: {narration}'''
    response = requests.post(GROQ_URL, headers={"Authorization": f"Bearer {key}"}, json={
        "model": "openai/gpt-oss-120b", "temperature": 0.2, "max_tokens": 9000,
        "messages": [{"role": "system", "content": "Return valid JSON only. Preserve full narration, do not summarize."},
                     {"role": "user", "content": prompt}],
    }, timeout=90)
    response.raise_for_status()
    content = response.json()["choices"][0]["message"]["content"].strip()
    content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content)
    data = json.loads(content)
    result = {}
    for code in LANGUAGES:
        row = data.get(code)
        if not isinstance(row, dict) or not all(str(row.get(k, "")).strip() for k in ("title", "description", "narration")):
            raise RuntimeError(f"Incomplete translation for {code}")
        result[code] = {k: str(row[k]).strip() for k in ("title", "description", "narration")}
    return result


def _sentences(text: str) -> list[str]:
    bits = re.split(r"(?<=[.!?。؟])\s+", text.strip())
    return [x.strip() for x in bits if x.strip()]


def make_srt(narration: str, duration: float = 69.0) -> str:
    sentences = _sentences(narration)
    if not sentences:
        raise ValueError("empty narration")
    weights = [max(1, len(s.split())) for s in sentences]
    total = sum(weights)
    def stamp(sec):
        ms = round(sec * 1000)
        h, rem = divmod(ms, 3_600_000); m, rem = divmod(rem, 60_000); s, ms = divmod(rem, 1000)
        return f"{h:02}:{m:02}:{s:02},{ms:03}"
    cues, elapsed = [], 0.0
    for i, (sentence, weight) in enumerate(zip(sentences, weights), 1):
        end = duration if i == len(sentences) else elapsed + duration * weight / total
        cues.append(f"{i}\n{stamp(elapsed)} --> {stamp(end)}\n{sentence}\n")
        elapsed = end
    return "\n".join(cues)


async def _synthesize(text: str, voice: str, path: Path):
    await edge_tts.Communicate(text, voice, rate="+8%").save(str(path))


def prepare_language_assets(item: dict, workdir: Path, youtube_id: str, yt, media_upload_cls=None) -> dict:
    """Translate full narration, add YouTube localizations/subtitles, and create dub files.

    The Data API supports localized metadata and caption tracks, but not alternate audio
    track uploads. MP3 dubs are saved as workflow artifacts for Studio's multi-language audio UI.
    """
    qa = item.get("qa") or {}
    narration = str(qa.get("narration") or "").strip()
    if not narration:
        return {"status": "skipped", "reason": "narration_missing"}
    title = str(item.get("title") or "Behind The Curtain")
    description = str(item.get("caption") or "")
    translations = translate_story(title, description, narration)
    workdir.mkdir(parents=True, exist_ok=True)
    inserted, dub_files = [], []
    if media_upload_cls is None:
        from googleapiclient.http import MediaFileUpload as media_upload_cls
    try:
        current = yt.videos().list(part="snippet,localizations", id=youtube_id).execute()["items"][0]
        snippet = current["snippet"]
        localizations = dict(current.get("localizations") or {})
        for code, row in translations.items():
            localizations[code] = {"title": row["title"][:100], "description": row["description"][:5000]}
        yt.videos().update(part="snippet,localizations", body={
            "id": youtube_id,
            "snippet": {"title": snippet["title"], "description": snippet.get("description", ""),
                        "categoryId": snippet.get("categoryId", "27"), "defaultLanguage": "en",
                        "defaultAudioLanguage": "en", **({"tags": snippet["tags"]} if snippet.get("tags") else {})},
            "localizations": localizations,
        }).execute()
        for code, row in translations.items():
            srt = workdir / f"{youtube_id}.{code}.srt"
            srt.write_text(make_srt(row["narration"]), encoding="utf-8-sig")
            result = yt.captions().insert(part="snippet", body={
                "snippet": {"videoId": youtube_id, "language": code, "name": f"{LANGUAGES[code][0]} — translated",
                            "isDraft": False},
            }, media_body=media_upload_cls(str(srt), mimetype="application/octet-stream")).execute()
            inserted.append({"language": code, "caption_id": result.get("id")})
        for code, row in translations.items():
            mp3 = workdir / f"{youtube_id}.{code}.mp3"
            asyncio.run(_synthesize(row["narration"], LANGUAGES[code][1], mp3))
            dub_files.append(str(mp3))
    except Exception:
        # Caller records partial outcome. Never fail/delist the original Short.
        raise
    return {"status": "prepared", "languages": ["en", *translations.keys()],
            "localized_metadata": list(translations), "caption_tracks": inserted,
            "dub_audio_files": dub_files, "dub_tracks_attached": False,
            "note": "YouTube Data API does not expose upload of alternate audio tracks; add MP3s in Studio."}

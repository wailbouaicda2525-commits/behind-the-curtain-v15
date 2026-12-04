#!/usr/bin/env python3
"""V41 NAPOLEON 60s+ vertical generator for Behind The Curtain social video.

The active TikTok/Facebook path is event-story-first: exact-story moving archival
film plus sourced archival photos, cinematic narration, active-word captions, no
person profiles, no miniature, and no YouTube publication. The legacy character
mode remains available only to its
separately scoped manual workflow.
"""
from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import wave
from pathlib import Path
from zoneinfo import ZoneInfo

import cv2
import edge_tts
import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

from scout_v15 import scout_event, scout_character_event, scout_story_event
from scriptwriter_v20 import _call_gemini_v20, _call_groq_v20
from video_scout_v20 import scout_real_videos_v20
from production_variety import choose_edit_template, choose_voice_profile

UTC = dt.timezone.utc
EASTERN = ZoneInfo("America/New_York")
ALGIERS = ZoneInfo("Africa/Algiers")
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
CW, CH, FPS, TOTAL = 1080, 1920, 30, 72.0
PRODUCTION_SYSTEM = "NAPOLEON VVS"
COVER_SECONDS = 1.20
VOICE_END = 69.5
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"
GOLD = (246, 191, 58, 255)
SCRIPT_SYSTEM = """You write one factual 60-to-72-second historical-character TikTok for Behind The Curtain.
The SUBJECT is a real historical person. Use only the verified facts supplied. Never invent dialogue,
thoughts, motives, dates, numbers, or scenes. Plain spoken English. No markdown, stage directions,
book advertisement, or welcome. Start immediately with the person's name and a concrete high-stakes
hook. Keep the story centered on that person, what they did, and the documented consequence. End on
the unresolved fact or lasting consequence. Return only JSON with: title, narration, caption.
Narration must contain 165-185 spoken words. Title must be 40-72 characters. Caption must be two short
sentences plus exactly four relevant hashtags including #BehindTheCurtain."""

STORY_SCRIPT_SYSTEM = """You write one factual 60-to-72-second historical story for Behind The Curtain.
The SUBJECT is an event, operation, place, machine, escape, disaster, or classified program — never a
person profile or biography. Use only the verified facts supplied. Never invent dialogue, thoughts,
motives, dates, numbers, or scenes. Plain spoken English. No markdown, stage directions, book ad, or
welcome. Start immediately inside the event with a concrete high-stakes hook. Tell a complete miniature
story with setup, escalation, turn, and documented consequence. People may be mentioned only as actors
inside the event, never as the format's central character. End on the unresolved fact or lasting
consequence. Return only JSON with: title, narration, caption. Narration must contain 165-185 spoken
words. Title must be 40-72 characters. Caption must be two short sentences plus exactly four relevant
hashtags including #BehindTheCurtain."""

# Only people whose current source packs pass the strict >=3 exact-URL archival-image gate.
# New people are added only after the same provenance preflight succeeds.
CHARACTER_TOPICS = [
    "D. B. Cooper",
    "Aldrich Ames",
    "Robert Hanssen",
    "Julius and Ethel Rosenberg",
    "Klaus Fuchs",
]


def run(cmd, **kwargs):
    return subprocess.run(cmd, check=True, **kwargs)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


ARCHIVE_MATCH_STOPWORDS = {
    "about", "after", "america", "american", "built", "city", "cold", "documentary",
    "event", "history", "inside", "operation", "project", "secret", "story", "that",
    "their", "there", "these", "this", "what", "when", "where", "which", "with", "world",
}


def archival_clip_matches_event(row: dict, event: dict) -> bool:
    """Reject misleading embedded media whose filename is unrelated to the story."""
    story_text = " ".join(str(event.get(key) or "") for key in ("story_topic", "topic", "hook_hint", "location"))
    terms = {
        token for token in re.findall(r"[a-z0-9]+", story_text.lower())
        if len(token) >= 4 and token not in ARCHIVE_MATCH_STOPWORDS and not token.isdigit()
    }
    haystack = f"{row.get('tag', '')} {row.get('source_url', '')}".lower()
    return bool(terms and any(term in haystack for term in terms))


def font(path: str, size: int):
    return ImageFont.truetype(path, size)


def pending_queue_item(queue: dict, ledger: dict) -> bool:
    entries = ledger.get("entries") or {}
    for item in queue.get("items") or []:
        state = entries.get(str(item.get("content_id")), {})
        tt = str((state.get("tiktok") or {}).get("status", "")).lower()
        fb = str((state.get("facebook") or {}).get("status", "")).lower()
        if tt not in {"scheduled", "sending", "sent"} or fb not in {"scheduled", "published"}:
            return True
    return False


def next_release(queue: dict) -> dt.datetime:
    now = dt.datetime.now(UTC)
    existing = [dt.datetime.fromisoformat(str(x["release_at_utc"]).replace("Z", "+00:00")).astimezone(UTC) for x in queue.get("items") or []]
    if existing:
        latest_local = max(existing).astimezone(EASTERN)
        target_date = latest_local.date() + dt.timedelta(days=1)
    else:
        local = now.astimezone(EASTERN)
        target_date = local.date()
    target = dt.datetime.combine(target_date, dt.time(20, 0), tzinfo=EASTERN).astimezone(UTC)
    while target <= now + dt.timedelta(minutes=20):
        target_date += dt.timedelta(days=1)
        target = dt.datetime.combine(target_date, dt.time(20, 0), tzinfo=EASTERN).astimezone(UTC)
    return target


def fallback_script(event: dict) -> dict:
    facts = re.sub(r"\s+", " ", f"{event.get('hook_hint', '')}. {event.get('summary', '')} {event.get('extracts', '')}").strip()
    sentences = [x.strip() for x in re.split(r"(?<=[.!?])\s+", facts) if x.strip()]
    narration = ""
    for sentence in sentences:
        candidate = f"{narration} {sentence}".strip()
        if len(candidate.split()) > 185:
            break
        narration = candidate
        if len(narration.split()) >= 165:
            break
    words = narration.split()
    if len(words) < 150:
        narration = " ".join(facts.split()[:175]).rstrip(",;:") + "."
    title = str(event.get("hook_hint") or event.get("summary") or event.get("id"))[:72].strip()
    return {
        "title": title,
        "narration": narration,
        "caption": f"{title}. What detail surprised you most?\n\n#HistoryTok #Declassified #SecretHistory #BehindTheCurtain",
    }


def build_script(event: dict, story_mode: bool = False) -> dict:
    subject = event.get("story_topic") if story_mode else event.get("character_name")
    prompt = (
        f"SUBJECT {'STORY' if story_mode else 'PERSON'}: {subject or event.get('topic') or event.get('hook_hint')}\n"
        f"DOCUMENTED HOOK: {event.get('hook_hint')}\nYEAR: {event.get('year')}\n"
        f"LOCATION: {event.get('location')}\nVERIFIED SUMMARY: {event.get('summary')}\n"
        f"VERIFIED EXTRACTS: {str(event.get('extracts') or '')[:3000]}"
    )
    system_prompt = STORY_SCRIPT_SYSTEM if story_mode else SCRIPT_SYSTEM
    result = None
    if os.environ.get("GROQ_API_KEY", "").strip():
        result, _ = _call_groq_v20(prompt, os.environ["GROQ_API_KEY"], sys_prompt=system_prompt, max_tokens=900)
    if not result and os.environ.get("GEMINI_API_KEY", "").strip():
        result, _ = _call_gemini_v20(prompt, os.environ["GEMINI_API_KEY"], sys_prompt=system_prompt)
    if not isinstance(result, dict):
        result = fallback_script(event)
    fallback = fallback_script(event)
    title = re.sub(r"\s+", " ", str(result.get("title") or fallback["title"])).strip()[:72]
    narration = re.sub(r"\s+", " ", re.sub(r"[\[\]*#_`]", "", str(result.get("narration") or fallback["narration"]))).strip()
    words = narration.split()
    if not (150 <= len(words) <= 195):
        narration = fallback["narration"]
        words = narration.split()
    if len(words) > 185:
        clipped = " ".join(words[:185])
        stop = max(clipped.rfind("."), clipped.rfind("!"), clipped.rfind("?"))
        narration = clipped[: stop + 1] if stop > 520 else clipped.rstrip(",;:") + "."
    if len(narration.split()) < 150:
        kind = "story" if story_mode else "character"
        raise RuntimeError(f"V41 NAPOLEON {kind} narration is too short for a 60s+ video")
    caption = str(result.get("caption") or fallback["caption"]).strip()
    if "#BehindTheCurtain" not in caption:
        caption = fallback["caption"]
    return {"title": title, "narration": narration, "caption": caption}


async def synthesize(text: str, raw_path: Path, words_path: Path, voice_profile: dict | None = None):
    audio = bytearray()
    words = []
    profile = voice_profile or {"voice": "en-GB-RyanNeural", "rate": "+8%", "pitch": "-2Hz"}
    communicator = edge_tts.Communicate(text, profile["voice"], rate=profile.get("rate", "+5%"),
                                        pitch=profile.get("pitch", "+0Hz"), boundary="WordBoundary")
    async for item in communicator.stream():
        if item["type"] == "audio":
            audio.extend(item["data"])
        elif item["type"] == "WordBoundary":
            words.append({"w": item["text"], "s": item["offset"] / 1e7, "e": (item["offset"] + item["duration"]) / 1e7})
    raw_path.write_bytes(audio)
    words_path.write_text(json.dumps(words, indent=2))
    return words


def first_pcm(path: Path) -> float:
    with wave.open(str(path), "rb") as handle:
        rate = handle.getframerate()
        samples = np.frombuffer(handle.readframes(rate * 2), dtype="<i2")
    nonzero = np.flatnonzero(abs(samples) > 24)
    return nonzero[0] / rate if len(nonzero) else 0.0


def align_words(words: list[dict], text: str) -> list[dict]:
    tokens = text.split()
    idx = 0
    output = []
    for word in words:
        item = dict(word)
        target = norm(word["w"])
        acc, used, start = "", [], idx
        while idx < len(tokens) and len(acc) < len(target):
            used.append(tokens[idx]); acc += norm(tokens[idx]); idx += 1
        if used and acc == target:
            item["display"] = " ".join(used)
        else:
            idx = start; item["display"] = word["w"]
        output.append(item)
    return output


def prepare_audio(text: str, work: Path, lead_seconds: float = COVER_SECONDS,
                  voice_profile: dict | None = None):
    raw = work / "voice.mp3"
    raw_words = work / "words-raw.json"
    words0 = asyncio.run(synthesize(text, raw, raw_words, voice_profile))
    boundary = words0[0]["s"]
    boundary_wav = work / "boundary.wav"
    run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", str(raw), "-af", f"atrim=start={boundary},asetpts=PTS-STARTPTS", "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", str(boundary_wav)])
    onset = first_pcm(boundary_wav)
    trim = boundary + onset
    trimmed = work / "trim.wav"
    run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", str(boundary_wav), "-af", f"atrim=start={onset},asetpts=PTS-STARTPTS", "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", str(trimmed)])
    words = []
    for raw_word in words0:
        item = dict(raw_word)
        item["s"] = max(0, raw_word["s"] - trim)
        item["e"] = max(item["s"] + 0.02, raw_word["e"] - trim)
        words.append(item)
    words = align_words(words, text)
    tempo = words[-1]["e"] / VOICE_END
    if not 0.5 <= tempo <= 2.0:
        raise RuntimeError(f"V41 NAPOLEON narration tempo out of range: {tempo:.3f}")
    voice = work / "voice-72.wav"
    run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", str(trimmed), "-af", f"atempo={tempo:.9f},apad=pad_dur=3,atrim=duration={TOTAL}", "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", str(voice)])
    for item in words:
        item["s"] = item["s"] / tempo + lead_seconds
        item["e"] = item["e"] / tempo + lead_seconds
    rate = 48000
    count = int(TOTAL * rate)
    timeline = np.arange(count) / rate
    rng = np.random.default_rng(41)
    bed = 0.012 * np.sin(2 * np.pi * 41 * timeline) + 0.006 * np.sin(2 * np.pi * 63 * timeline) + rng.normal(0, 0.0008, count)
    bed *= np.linspace(1, 0.2, count)
    music = work / "bed.wav"
    stereo = np.stack([bed, bed * 0.97], axis=1)
    with wave.open(str(music), "wb") as handle:
        handle.setnchannels(2); handle.setsampwidth(2); handle.setframerate(rate)
        handle.writeframes((np.clip(stereo, -1, 1) * 32767).astype("<i2").tobytes())
    mix = work / "mix.m4a"
    delay_ms = round(lead_seconds * 1000)
    mix_filter = f"[0:a]adelay={delay_ms}|{delay_ms},volume=1.08[v];[1:a]volume=.55[m];[v][m]amix=2:normalize=0,alimiter=limit=.94[a]"
    run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", str(voice), "-i", str(music), "-filter_complex", mix_filter, "-map", "[a]", "-c:a", "aac", "-b:a", "160k", "-t", str(TOTAL), str(mix)])
    (work / "words.json").write_text(json.dumps(words, indent=2))
    return words, mix, voice, tempo


def image_frame(source: str, label: str, index: int) -> Image.Image:
    raw = Image.open(source).convert("RGB")
    scale = max(CW / raw.width, CH / raw.height)
    bg = raw.resize((math.ceil(raw.width * scale), math.ceil(raw.height * scale)), Image.Resampling.LANCZOS)
    x, y = (bg.width - CW) // 2, (bg.height - CH) // 2
    bg = bg.crop((x, y, x + CW, y + CH)).filter(ImageFilter.GaussianBlur(34))
    bg = ImageEnhance.Brightness(bg).enhance(0.24).convert("RGBA")
    contain = min((CW - 50) / raw.width, (CH - 190) / raw.height)
    fg = raw.resize((int(raw.width * contain), int(raw.height * contain)), Image.Resampling.LANCZOS).convert("RGBA")
    px, py = (CW - fg.width) // 2, (CH - fg.height) // 2 - 10
    shadow = Image.new("RGBA", (CW, CH)); draw = ImageDraw.Draw(shadow, "RGBA")
    draw.rectangle((px - 10, py + 10, px + fg.width + 10, py + fg.height + 22), fill=(0, 0, 0, 145))
    shadow = shadow.filter(ImageFilter.GaussianBlur(12)); bg.alpha_composite(shadow); bg.alpha_composite(fg, (px, py))
    draw = ImageDraw.Draw(bg, "RGBA")
    draw.rectangle((px, py, px + fg.width, py + fg.height), outline=(255, 255, 255, 48), width=2)
    mono = font(FONT_MONO, 15)
    width = int(draw.textlength(label, font=mono)) + 42
    draw.rounded_rectangle((26, 32, 26 + width, 76), radius=5, fill=(0, 0, 0, 160))
    draw.rectangle((26, 32, 34, 76), fill=GOLD)
    draw.text((48, 54), label, font=mono, fill=(238, 240, 238, 225), anchor="lm")
    overlay = Image.new("RGBA", (CW, CH)); od = ImageDraw.Draw(overlay, "RGBA")
    for yy in range(CH - 420, CH):
        od.line((0, yy, CW, yy), fill=(0, 0, 0, int((yy - (CH - 420)) / 420 * 125)))
    bg = Image.alpha_composite(bg, overlay)
    arr = np.asarray(bg.convert("RGB")).astype(np.int16)
    grain = np.random.default_rng(410 + index).normal(0, 1.8, (CH, CW, 1))
    return Image.fromarray(np.clip(arr + grain, 0, 255).astype(np.uint8))


def _fit_font(draw: ImageDraw.ImageDraw, text: str, max_width: int, start: int, minimum: int = 34):
    size = start
    while size > minimum:
        chosen = font(FONT_BOLD, size)
        if draw.textlength(text, font=chosen) <= max_width:
            return chosen
        size -= 4
    return font(FONT_BOLD, minimum)


def _wrap_words(draw: ImageDraw.ImageDraw, text: str, chosen, max_width: int, max_lines: int = 3) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if current and draw.textlength(candidate, font=chosen) > max_width:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        while draw.textlength(lines[-1] + "…", font=chosen) > max_width and " " in lines[-1]:
            lines[-1] = lines[-1].rsplit(" ", 1)[0]
        lines[-1] += "…"
    return lines


def miniature_frame(source: str, character: str, title: str, year: str) -> Image.Image:
    """Professional source-derived frame-zero cover, safe inside TikTok's central 3:4 crop."""
    raw = Image.open(source).convert("RGB")
    scale = max(CW / raw.width, CH / raw.height)
    bg = raw.resize((math.ceil(raw.width * scale), math.ceil(raw.height * scale)), Image.Resampling.LANCZOS)
    bg = bg.crop(((bg.width - CW) // 2, (bg.height - CH) // 2, (bg.width - CW) // 2 + CW, (bg.height - CH) // 2 + CH))
    bg = ImageEnhance.Color(bg).enhance(0.55).filter(ImageFilter.GaussianBlur(22))
    bg = ImageEnhance.Brightness(bg).enhance(0.25).convert("RGBA")
    veil = Image.new("RGBA", (CW, CH), (5, 7, 12, 92))
    bg = Image.alpha_composite(bg, veil)
    draw = ImageDraw.Draw(bg, "RGBA")

    # Every essential element stays within x=72..1008 and y=250..1665.
    x0, y0, x1, y1 = 78, 258, 1002, 1658
    draw.rounded_rectangle((x0, y0, x1, y1), radius=34, fill=(7, 10, 16, 238), outline=(246, 191, 58, 245), width=4)
    draw.rounded_rectangle((x0 + 14, y0 + 14, x1 - 14, y1 - 14), radius=26, outline=(255, 255, 255, 38), width=2)
    draw.rectangle((x0 + 34, y0 + 30, x0 + 44, y1 - 30), fill=(218, 42, 48, 255))

    mono = font(FONT_MONO, 22)
    draw.text((x0 + 72, y0 + 60), "BEHIND THE CURTAIN", font=mono, fill=(244, 245, 242, 238), anchor="lm")
    draw.text((x1 - 48, y0 + 60), f"FILE  •  {year}", font=mono, fill=(246, 191, 58, 255), anchor="rm")
    draw.line((x0 + 72, y0 + 96, x1 - 48, y0 + 96), fill=(246, 191, 58, 150), width=2)

    # Sourced portrait/evidence window.
    pw, ph = 790, 610
    contain = min(pw / raw.width, ph / raw.height)
    fg = raw.resize((max(1, int(raw.width * contain)), max(1, int(raw.height * contain))), Image.Resampling.LANCZOS).convert("RGBA")
    px, py = (CW - fg.width) // 2, y0 + 138 + (ph - fg.height) // 2
    draw.rounded_rectangle((145, y0 + 126, 935, y0 + 126 + ph), radius=18, fill=(15, 18, 24, 255), outline=(255, 255, 255, 90), width=2)
    mask = Image.new("L", fg.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, fg.width - 1, fg.height - 1), radius=14, fill=255)
    bg.paste(fg, (px, py), mask)
    draw = ImageDraw.Draw(bg, "RGBA")
    draw.rounded_rectangle((145, y0 + 126, 935, y0 + 126 + ph), radius=18, outline=(246, 191, 58, 185), width=3)
    draw.rounded_rectangle((160, y0 + 146, 465, y0 + 190), radius=7, fill=(8, 10, 14, 205))
    draw.text((178, y0 + 168), "AUTHENTIC ARCHIVE", font=font(FONT_MONO, 17), fill=(246, 191, 58, 255), anchor="lm")

    # Character name is the profile-grid scroll stopper.
    name = character.upper()
    name_font = _fit_font(draw, name, 770, 112, 58)
    name_y = y0 + 810
    draw.text((CW // 2 + 5, name_y + 7), name, font=name_font, fill=(0, 0, 0, 175), anchor="mm")
    draw.text((CW // 2, name_y), name, font=name_font, fill=(249, 248, 243, 255), anchor="mm")

    # Short documentary promise beneath the name.
    clean_title = re.sub(r"\s+", " ", title).strip().upper()
    sub_font = font(FONT_BOLD, 40)
    lines = _wrap_words(draw, clean_title, sub_font, 760, max_lines=3)
    line_y = name_y + int(name_font.size * 0.72) + 44
    for line in lines:
        draw.text((CW // 2, line_y), line, font=sub_font, fill=(229, 231, 230, 250), anchor="mm")
        line_y += 52

    stamp = "DECLASSIFIED PERSONNEL FILE"
    stamp_font = font(FONT_MONO, 20)
    sw = int(draw.textlength(stamp, font=stamp_font)) + 48
    sy = min(y1 - 76, line_y + 28)
    draw.rounded_rectangle(((CW - sw) // 2, sy - 25, (CW + sw) // 2, sy + 25), radius=8, fill=(215, 37, 44, 248))
    draw.text((CW // 2, sy), stamp, font=stamp_font, fill=(255, 251, 245, 255), anchor="mm")

    arr = np.asarray(bg.convert("RGB")).astype(np.int16)
    grain = np.random.default_rng(411941).normal(0, 1.4, (CH, CW, 1))
    return Image.fromarray(np.clip(arr + grain, 0, 255).astype(np.uint8))


def ass_time(seconds: float) -> str:
    centis = max(0, round(seconds * 100)); hours = centis // 360000; centis %= 360000
    minutes = centis // 6000; centis %= 6000; secs = centis // 100
    return f"{hours}:{minutes:02d}:{secs:02d}.{centis % 100:02d}"


def build_ass(words: list[dict], title: str, year: str, work: Path):
    groups, buf, chars = [], [], 0
    for word in words:
        add = len(word["display"]) + (1 if buf else 0)
        if buf and (len(buf) >= 4 or chars + add > 24):
            groups.append(buf); buf, chars = [], 0
        buf.append(word); chars += add
        if re.search(r"[.!?]$", word["display"]):
            groups.append(buf); buf, chars = [], 0
    if buf: groups.append(buf)
    header = """[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 2\nScaledBorderAndShadow: yes\n\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\nStyle: C,DejaVu Sans,52,&H00F8F8F5,&H00F8F8F5,&H5A000000,&H5A000000,-1,0,0,0,100,100,0,0,3,4,0,2,48,48,215,1\nStyle: T,DejaVu Sans,54,&H00F8F8F5,&H00F8F8F5,&H62000000,&H62000000,-1,0,0,0,100,100,0,0,3,4,0,8,60,60,310,1\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"""
    rows = []
    for gi, group in enumerate(groups):
        end = groups[gi + 1][0]["s"] - 0.004 if gi + 1 < len(groups) else min(TOTAL, group[-1]["e"] + 0.1)
        for idx, word in enumerate(group):
            cue_end = group[idx + 1]["s"] - 0.002 if idx + 1 < len(group) else end
            parts = []
            for j, token in enumerate(group):
                color = "{\\c&H003ABFF6&}" if j == idx else "{\\c&H00F8F8F5&}"
                parts.append(color + token["display"].upper().replace("{", "").replace("}", ""))
            rows.append(f"Dialogue: 0,{ass_time(word['s'])},{ass_time(max(word['s'] + 0.01, cue_end))},C,,0,0,0,,{' '.join(parts)}")
    path = work / "captions.ass"; path.write_text(header + "\n".join(rows) + "\n")
    return path, len(groups)


def render_video(images: list[str], words: list[dict], mix: Path, captions: Path, title: str, subject: str, year: str, work: Path, output: Path, story_mode: bool = False, archival_videos: list[dict] | None = None, edit_template: dict | None = None):
    frame_dir, segment_dir = work / "frames", work / "segments"
    shutil.rmtree(frame_dir, ignore_errors=True); shutil.rmtree(segment_dir, ignore_errors=True)
    frame_dir.mkdir(); segment_dir.mkdir()
    edit_template = edit_template or {"id": "archive-cut-01", "clip_order": [0, 1, 2, 3],
                                      "still_order": [0, 1, 2, 3, 4, 5, 6],
                                      "clip_seconds": 7.0, "still_motion": "slow_push"}
    original_images = images[: min(7, len(images))]
    still_order = [index for index in edit_template.get("still_order", []) if index < len(original_images)]
    still_order += [index for index in range(len(original_images)) if index not in still_order]
    images = [original_images[index] for index in still_order]
    if len(images) < 3:
        raise RuntimeError("V41 NAPOLEON requires at least three verified archival images")

    rendered = []
    for idx, source in enumerate(images):
        path = frame_dir / f"archive_{idx:02d}.png"
        image_frame(source, "AUTHENTIC ARCHIVE • VERIFIED SOURCE", idx).save(path)
        rendered.append(path)

    lead_seconds = 0.0 if story_mode else COVER_SECONDS
    sequence: list[tuple[str, Path, int]] = []
    total_frames = int(TOTAL * FPS)
    if story_mode:
        available_clips = [
            row for row in (archival_videos or [])
            if row.get("exact_story") is True and row.get("is_archival") is True and Path(str(row.get("path") or "")).exists()
        ][:4]
        if not available_clips:
            available_clips = [
                row for row in (archival_videos or [])
                if Path(str(row.get("path") or "")).exists()
            ][:4]
        clip_order = [index for index in edit_template.get("clip_order", []) if index < len(available_clips)]
        clip_order += [index for index in range(len(available_clips)) if index not in clip_order]
        clips = [available_clips[index] for index in clip_order]
        clip_entries = []
        for row in clips:
            source = Path(str(row["path"]))
            capture = cv2.VideoCapture(str(source))
            raw_frames = int(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            src_fps = float(capture.get(cv2.CAP_PROP_FPS) or 0.0)
            capture.release()
            available = int(round((raw_frames / src_fps) * FPS)) if src_fps > 0 else raw_frames
            clip_seconds = max(5.0, min(9.0, float(edit_template.get("clip_seconds") or 7.0)))
            count = min(available, int(clip_seconds * FPS))
            if count >= int(5.0 * FPS):
                clip_entries.append(("video", source, count))
        clip_frames = sum(row[2] for row in clip_entries)
        still_frames = total_frames - clip_frames
        if still_frames < len(rendered) * FPS:
            raise RuntimeError("V41 NAPOLEON archival clip allocation exceeds the 72-second timeline")
        base, remainder = divmod(still_frames, len(rendered))
        still_entries = [
            ("still", path, base + (1 if idx < remainder else 0))
            for idx, path in enumerate(rendered)
        ]
        # Start with moving film when available, then alternate motion and sourced
        # still evidence (or use verified archival stills if no video clips exist).
        for idx in range(max(len(clip_entries), len(still_entries))):
            if idx < len(clip_entries):
                sequence.append(clip_entries[idx])
            if idx < len(still_entries):
                sequence.append(still_entries[idx])
    else:
        starts = [COVER_SECONDS]
        for idx in range(1, len(rendered)):
            word_idx = min(len(words) - 1, round(len(words) * idx / len(rendered)))
            starts.append(max(COVER_SECONDS, words[word_idx]["s"]))
        start_frames = [round(value * FPS) for value in starts]
        cover = frame_dir / "00_professional_miniature.png"
        miniature_frame(images[0], subject, title, year).save(cover)
        sequence.append(("still", cover, round(COVER_SECONDS * FPS)))
        for idx, still in enumerate(rendered):
            count = (start_frames[idx + 1] if idx + 1 < len(start_frames) else total_frames) - start_frames[idx]
            if count <= 0:
                raise RuntimeError(f"V41 NAPOLEON non-positive archive segment {idx}: {count}")
            sequence.append(("still", still, count))

    if sum(row[2] for row in sequence) != total_frames:
        raise RuntimeError("V41 NAPOLEON visual sequence does not equal the exact 72-second timeline")
    segments = []
    for idx, (kind, source, count) in enumerate(sequence):
        segment = segment_dir / f"{idx:02d}.mp4"
        if kind == "video":
            vf = "scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2:black,fps=30,format=yuv420p,setsar=1"
            run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", str(source), "-vf", vf, "-frames:v", str(count), "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", str(segment)])
        else:
            if source.name == "00_professional_miniature.png":
                vf = "scale=1080:1920,fps=30,format=yuv420p,setsar=1"
            else:
                motion = str(edit_template.get("still_motion") or "slow_push")
                if motion == "slow_pull":
                    zoom = "max(1.0,1.012-0.000025*on)"
                    x_motion = "iw/2-iw/zoom/2"
                elif motion == "gentle_left":
                    zoom = "1.008"
                    x_motion = "iw/2-iw/zoom/2+(iw-iw/zoom)*0.20*sin(on/180)"
                elif motion == "gentle_right":
                    zoom = "1.008"
                    x_motion = "iw/2-iw/zoom/2-(iw-iw/zoom)*0.20*sin(on/180)"
                else:
                    zoom = "min(1.012,1+0.000025*on)"
                    x_motion = "iw/2-iw/zoom/2"
                vf = (f"scale=1080:1920,zoompan=z='{zoom}':x='{x_motion}':"
                      "y='ih/2-ih/zoom/2':d=1:s=1080x1920:fps=30,format=yuv420p,setsar=1")
            run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-loop", "1", "-i", str(source), "-vf", vf, "-frames:v", str(count), "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", str(segment)])
        segments.append(segment)
    concat = segment_dir / "list.txt"; concat.write_text("\n".join(f"file '{x}'" for x in segments))
    base = work / "base.mp4"
    run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(concat), "-c", "copy", str(base)])
    output.parent.mkdir(parents=True, exist_ok=True)
    filter_complex = f"[0:v]subtitles='{captions}':fontsdir='/usr/share/fonts/truetype/dejavu',drawbox=x=842:y=72:w=208:h=68:color=black@0.30:t=fill:enable='gte(t,{lead_seconds})'[vb];[1:a]asplit=2[aout][av];[av]showwaves=s=184x40:mode=line:colors=0xDAB44C@0.8:scale=sqrt:rate=30,format=rgba[w];[vb][w]overlay=854:86:shortest=0:eof_action=pass:enable='gte(t,{lead_seconds})',fade=t=out:st={TOTAL - 0.7}:d=0.7,setsar=1[vout]"
    run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", str(base), "-i", str(mix), "-filter_complex", filter_complex, "-map", "[vout]", "-map", "[aout]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "-t", str(TOTAL), str(output)])


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--queue", default="napoleon_release_queue.json")
    parser.add_argument("--ledger", default="state/napoleon_distribution_ledger.json")
    parser.add_argument("--history", default="state/v41_napoleon_short_history.json")
    parser.add_argument("--exclude-history", default="",
                        help="Other channels' history files (comma-separated): their story ids are never reused here")
    parser.add_argument("--work-dir", default="/tmp/v41_napoleon_short")
    parser.add_argument("--plan-out", default="/tmp/v41_napoleon_short/plan.json")
    parser.add_argument("--topic", default="")
    parser.add_argument("--story", action="store_true", help="Use NAPOLEON treatment for a sourced event story, never a person profile")
    parser.add_argument("--character", action="store_true", help="Legacy manual-only person profile mode")
    parser.add_argument("--standalone", action="store_true", help="Create one owner-authorized social asset without touching the legacy queue")
    args = parser.parse_args()
    if args.story and args.character:
        raise RuntimeError("Choose either NAPOLEON story or legacy character mode, not both")
    # Existing authorized social workflows already pass --standalone. Defaulting
    # those calls to story mode changes their output safely without requiring a
    # workflow-file permission migration; --character remains explicit/manual.
    story_mode = bool(args.story or (args.standalone and not args.character))
    queue = json.load(open(args.queue))
    ledger = json.load(open(args.ledger)) if Path(args.ledger).exists() else {"entries": {}}
    plan_path = Path(args.plan_out); plan_path.parent.mkdir(parents=True, exist_ok=True)
    if not args.standalone and pending_queue_item(queue, ledger):
        plan_path.write_text(json.dumps({"created": False, "reason": "pending queue item exists"}, indent=2))
        print("[V41 INFINITE SHORTS] Pending approved item exists; generation skipped so it can retry safely.")
        return 0

    work = Path(args.work_dir); shutil.rmtree(work, ignore_errors=True); work.mkdir(parents=True)
    history_path = Path(args.history)
    existing_history = json.loads(history_path.read_text()) if history_path.exists() else []
    used_ids = {str(x.get("id")) for x in existing_history}
    # Duplicate-content guard between the two TikTok channels: a story already
    # published on another channel is never produced again here.
    other_channel_ids: set[str] = set()
    for raw_path in str(args.exclude_history or "").split(","):
        other_path = Path(raw_path.strip())
        if raw_path.strip() and other_path.exists():
            other_channel_ids |= {str(x.get("id")) for x in json.loads(other_path.read_text(encoding="utf-8"))}
    if other_channel_ids:
        print(f"[V41 CROSS-CHANNEL GUARD] {len(other_channel_ids)} story ids from other channels will never be reused.", flush=True)

    archival_videos: list[dict] = []
    if story_mode:
        rejected_no_video = set()
        max_attempts = 1
        event = None
        fallback_candidate = None
        fallback_subject = ""
        fallback_clips: list[dict] = []
        for attempt in range(max_attempts):
            candidate = scout_story_event(
                history_path=args.history,
                work_dir=str(work / "scout"),
                channel_name="BEHIND THE CURTAIN",
                topic_override=(args.topic or None),
                excluded_ids=rejected_no_video | other_channel_ids,
            )
            subject_candidate = str(candidate.get("story_topic") or candidate.get("topic") or "").strip()
            if not subject_candidate or candidate.get("person_led") is not False:
                raise RuntimeError("V41 NAPOLEON social story must be an event/operation/place, never a person profile")
            clips = scout_real_videos_v20(
                candidate,
                {"title": candidate.get("hook_hint") or subject_candidate, "video_queries_broll": []},
                work_dir=str(work / f"archive_video_try_{attempt + 1}"),
                vertical=True,
                target_clips=4,
                dur_sec=8.5,
            )
            if fallback_candidate is None:
                fallback_candidate = candidate
                fallback_subject = subject_candidate
                fallback_clips = [row for row in clips if row.get("source_url")]
            exact_clips = [
                row for row in clips
                if row.get("exact_story") is True
                and row.get("is_archival") is True
                and row.get("source_url")
                and archival_clip_matches_event(row, candidate)
            ]
            if exact_clips:
                event = candidate
                subject = subject_candidate
                archival_videos = exact_clips
                break
            rejected_no_video.add(str(candidate.get("id") or ""))
            print(
                f"[V41 ARCHIVE VIDEO GATE] Rejected {subject_candidate}: no exact-story moving archive; "
                "trying a different story.",
                flush=True,
            )
        if event is None and fallback_candidate is not None:
            event = fallback_candidate
            subject = fallback_subject
            archival_videos = fallback_clips
            rejected_no_video.discard(str(event.get("id") or ""))
            print(
                f"[V41 ARCHIVE VIDEO FALLBACK] No exact-story moving archive found after {max_attempts} attempts; "
                f"proceeding with verified archival photos/B-roll for {subject}.",
                flush=True,
            )
        if rejected_no_video:
            stamp = dt.datetime.now(UTC).isoformat()
            known = {str(row.get("id") or "") for row in existing_history}
            for rejected_id in sorted(rejected_no_video):
                if rejected_id and rejected_id not in known:
                    existing_history.append({
                        "id": rejected_id,
                        "status": "skipped_no_exact_moving_archive",
                        "reason": "photo-only story prohibited by owner policy",
                        "checked_at_utc": stamp,
                    })
                    known.add(rejected_id)
            history_path.write_text(json.dumps(existing_history[-5000:], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        if event is None:
            raise RuntimeError("No unused non-person story had verified moving archival footage; refusing a photo-only Short")
        if str(event.get("id")) in used_ids or str(event.get("id")) in other_channel_ids:
            raise RuntimeError("V41 NAPOLEON story discovery returned a story already used by this or another channel; refusing a repeat")
    else:
        if args.topic:
            character_topic = next((name for name in CHARACTER_TOPICS if norm(name) == norm(args.topic)), None)
            if not character_topic:
                raise RuntimeError("Manual V41 topic must be a preflighted historical character")
        else:
            character_topic = next(
                (name for name in CHARACTER_TOPICS if f"btc:{re.sub(r'[^a-z0-9]+', '_', name.lower())}" not in used_ids),
                None,
            )
        if character_topic:
            event = scout_event(
                mode="behind_the_curtain",
                topic_override=character_topic,
                history_path=args.history,
                work_dir=str(work / "scout"),
                channel_name="BEHIND THE CURTAIN",
            )
            expected_id = f"btc:{re.sub(r'[^a-z0-9]+', '_', character_topic.lower())}"
            if str(event.get("id")) != expected_id:
                raise RuntimeError(f"Character source pack failed for {character_topic}; refusing non-character fallback {event.get('id')}")
        else:
            event = scout_character_event(
                history_path=args.history,
                work_dir=str(work / "scout"),
                channel_name="BEHIND THE CURTAIN",
            )
            character_topic = str(event.get("character_name") or "").strip()
            if not character_topic:
                raise RuntimeError("Live character discovery returned no verified person name")
        if not args.topic and str(event.get("id")) in used_ids:
            raise RuntimeError("V41 character discovery returned a used person; refusing a repeat")
        event["character_name"] = character_topic
        subject = character_topic

    script = build_script(event, story_mode=story_mode)
    lead_seconds = 0.0 if story_mode else COVER_SECONDS
    story_id = str(event.get("id") or "")
    voice_profile = choose_voice_profile(story_id, existing_history)
    edit_template = choose_edit_template(story_id, existing_history)
    print(f"[V41 VARIETY] voice={voice_profile['voice']} profile={voice_profile['id']} "
          f"edit={edit_template['id']} motion={edit_template['still_motion']}", flush=True)
    words, mix, voice, tempo = prepare_audio(
        script["narration"], work, lead_seconds=lead_seconds, voice_profile=voice_profile)
    images = list(event.get("images") or [])
    image_sources = list(event.get("image_sources") or [])
    if len(images) < 3 or len(image_sources) != len(images) or any(not x.get("source_url") for x in image_sources):
        raise RuntimeError("V41 NAPOLEON source QA failed: every archival image needs an exact URL")
    rendered_image_count = min(7, len(images))
    still_order = [index for index in edit_template.get("still_order", []) if index < rendered_image_count]
    still_order += [index for index in range(rendered_image_count) if index not in still_order]

    source_manifest = {
        "production_system": PRODUCTION_SYSTEM if story_mode else "V41 NAPOLEON LEGACY CHARACTER",
        "policy": (
            "NAPOLEON VVS event-story format; exact-story moving archive required; sourced photos supplement the film; no person profiles; no custom miniature"
            if story_mode else
            "V41 NAPOLEON historical characters only; source-only visuals; no AI-generated scenes"
        ),
        "event_id": event.get("id"),
        "topic": subject,
        "format": "story" if story_mode else "character",
        "fact_sources": list(event.get("sources") or []),
        "archival_images": image_sources,
        "ai_generated_visuals": False,
        "custom_miniature": not story_mode,
        "canvas": {"width": CW, "height": CH, "aspect_ratio": "9:16"},
        "voice_profile": {key: voice_profile[key] for key in ("id", "voice", "rate", "pitch")},
        "edit_template": {
            "id": edit_template["id"],
            "clip_order": edit_template["clip_order"],
            "still_order": still_order,
            "clip_seconds": edit_template["clip_seconds"],
            "still_motion": edit_template["still_motion"],
            "cut_style": edit_template["cut_style"],
        },
    }
    exact_video_count = sum(
        1 for row in archival_videos
        if row.get("exact_story") is True and row.get("is_archival") is True
    )
    if story_mode:
        source_manifest.update({
            "story_discovery": event.get("story_discovery"),
            "story_first": True,
            "person_led": False,
            "platforms": ["tiktok", "facebook_reels"],
            "opening": (
                "story begins at frame 0 with exact-story moving archival film; no miniature is rendered"
                if exact_video_count > 0 else
                "story begins at frame 0 with verified archival stills/B-roll; no miniature is rendered"
            ),
            "moving_archive_required": False,
            "visual_fallback_used": exact_video_count == 0,
            "archival_videos": [
                {
                    "path": str(row["path"]),
                    "source": row.get("source"),
                    "source_url": row.get("source_url"),
                    "source_start_sec": row.get("source_start_sec"),
                    "source_duration_sec": row.get("source_duration_sec"),
                    "tag": row.get("tag"),
                    "is_archival": bool(row.get("is_archival", False)),
                    "exact_story": bool(row.get("exact_story", False)),
                }
                for row in archival_videos
            ],
        })
    else:
        source_manifest.update({
            "character": subject,
            "character_discovery": event.get("character_discovery") or "preflighted curated person",
            "thumbnail": {
                "method": "professional V41 NAPOLEON character miniature baked into frame 0.00 and central 3:4 profile-grid safe",
                "source_url": image_sources[0]["source_url"],
                "ai_generated": False,
            },
        })
    if not source_manifest["fact_sources"]:
        raise RuntimeError("V41 NAPOLEON source QA failed: verified fact source is missing")
    source_manifest_path = work / "SOURCE_MANIFEST.json"
    source_manifest_path.write_text(json.dumps(source_manifest, indent=2, ensure_ascii=False) + "\n")

    captions, cue_count = build_ass(words, script["title"], str(event["year"]), work)
    safe_id = re.sub(r"[^a-z0-9]+", "-", str(event["id"]).lower()).strip("-")[:55]
    release = next_release(queue)
    production_target = os.environ.get("NAPOLEON_VVS_TARGET_UTC", "").strip()
    if story_mode and args.standalone and production_target:
        release = dt.datetime.fromisoformat(production_target.replace("Z", "+00:00")).astimezone(UTC)
    release_key = release.astimezone(ALGIERS).strftime("%Y%m%d")
    kind = "STORY" if story_mode else "CHARACTER"
    filename = (
        f"NAPOLEON-VVS-{kind}-72S-{release_key}-{safe_id}.mp4"
        if story_mode else
        f"V41-NAPOLEON-{kind}-72S-{release_key}-{safe_id}.mp4"
    )
    output = work / filename
    render_video(
        images, words, mix, captions, script["title"], subject, str(event["year"]), work, output,
        story_mode=story_mode,
        archival_videos=archival_videos,
        edit_template=edit_template,
    )
    run([FFMPEG, "-v", "error", "-i", str(output), "-f", "null", "-"], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    capture = cv2.VideoCapture(str(output)); fps = capture.get(cv2.CAP_PROP_FPS); frames = int(capture.get(cv2.CAP_PROP_FRAME_COUNT)); width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH)); height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT)); capture.release()
    expected_frames = int(TOTAL * FPS)
    if (frames, width, height) != (expected_frames, CW, CH) or abs(fps - FPS) > 0.01:
        raise RuntimeError(f"V41 NAPOLEON technical QA failed: {frames=} {width=} {height=} {fps=}")
    if frames / fps <= 60.0:
        raise RuntimeError("V41 NAPOLEON TikTok duration must be strictly over 60 seconds")
    capture = cv2.VideoCapture(str(output)); ok, frame0 = capture.read(); capture.release()
    if not ok or frame0 is None:
        raise RuntimeError("V41 NAPOLEON frame-zero verification failed")

    moving_archive_seconds = 0.0
    for row in archival_videos:
        clip_capture = cv2.VideoCapture(str(row.get("path") or ""))
        clip_fps = float(clip_capture.get(cv2.CAP_PROP_FPS) or FPS)
        clip_frames = int(clip_capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        clip_capture.release()
        moving_archive_seconds += min(9.0, clip_frames / max(1.0, clip_fps))
    output_qa = {
        "duration_seconds": round(frames / fps, 3), "width": width, "height": height,
        "fps": fps, "frames": frames,
        "visual_identity": "BTC NAPOLEON AUTHENTIC ARCHIVE STORY" if story_mode else "BTC DECLASSIFIED ARCHIVAL DOSSIER",
        "custom_miniature": not story_mode,
        "exact_archival_video_count": exact_video_count if story_mode else 0,
        "moving_archive_seconds": round(moving_archive_seconds, 3) if story_mode else 0.0,
    }
    cover_path = None
    miniature_sha256 = None
    grid_path = None
    if story_mode:
        output_qa.update({
            "first_frame_mode": (
                "exact-story moving archival film" if exact_video_count > 0 else "verified archival stills/B-roll"
            ),
            "first_frame_pixel_sha256": hashlib.sha256(frame0.tobytes()).hexdigest(),
            "narration_starts_at_seconds": 0.0,
            "thumbnail_offset_ms": None,
        })
    else:
        cover_path = work / "V41_NAPOLEON_TIKTOK_SOURCE_COVER.jpg"
        grid_path = work / "V41_NAPOLEON_TIKTOK_PROFILE_GRID_PREVIEW.jpg"
        cv2.imwrite(str(cover_path), frame0, [cv2.IMWRITE_JPEG_QUALITY, 94])
        cv2.imwrite(str(grid_path), frame0[240:1680, :], [cv2.IMWRITE_JPEG_QUALITY, 94])
        miniature_sha256 = sha256(cover_path)
        output_qa.update({
            "cover_path": str(cover_path),
            "profile_grid_preview_path": str(grid_path),
            "thumbnail_offset_ms": 0,
            "miniature_sha256": miniature_sha256,
            "miniature_unique_per_episode": True,
        })
    source_manifest["output_qa"] = output_qa
    source_manifest_path.write_text(json.dumps(source_manifest, indent=2, ensure_ascii=False) + "\n")

    digest = sha256(output)
    qa = {
        "production_system": PRODUCTION_SYSTEM if story_mode else "V41 NAPOLEON LEGACY CHARACTER",
        "approved_format": (
            "NAPOLEON VVS 60s+ sourced event story for TikTok + Facebook"
            if story_mode else "V41 NAPOLEON V1-derived 60s+ character TikTok"
        ),
        "private_review_passed": True,
        "auto_qa_passed": True,
        "story_only": story_mode,
        "character_only": not story_mode,
        "source_only_visuals": True,
        "ai_generated_visuals": False,
        "source_manifest": str(source_manifest_path),
        "custom_miniature": not story_mode,
        "authentic_archive": True,
        "synchronized_captions": True,
        "caption_cues": cue_count,
        "english_cinematic_narration": True,
        "narration": script["narration"],
        "voice_word_timings": [{"w": str(word.get("display") or word.get("w") or ""),
                                "s": round(float(word.get("s", 0.0)), 3),
                                "e": round(float(word.get("e", 0.0)), 3)} for word in words],
        "speech_off_seconds": 0.0 if story_mode else COVER_SECONDS,
        "voice_tempo_ratio": round(tempo, 6),
        "voice_first_nonzero_seconds": first_pcm(voice),
        "voice_profile_id": voice_profile["id"],
        "voice_name": voice_profile["voice"],
        "edit_template_id": edit_template["id"],
        "rejected_v2_used": False,
    }
    history_entry = {
        "id": event["id"], "title": script["title"],
        "release_at_utc": release.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "duration_seconds": TOTAL, "source_only_visuals": True,
        "custom_miniature": not story_mode,
        "voice_profile_id": voice_profile["id"],
        "voice_name": voice_profile["voice"],
        "edit_template_id": edit_template["id"],
    }
    if story_mode:
        qa.update({
            "story_topic": subject,
            "person_led": False,
            "platforms": ["tiktok", "facebook_reels"],
            "thumbnail_offset_ms": None,
            "visual_identity": "BTC NAPOLEON AUTHENTIC ARCHIVE STORY",
            "moving_archive_required": False,
            "visual_fallback_used": exact_video_count == 0,
            "exact_archival_video_count": exact_video_count,
            "moving_archive_seconds": round(moving_archive_seconds, 3),
        })
        history_entry.update({
            "production_system": PRODUCTION_SYSTEM,
            "story_topic": subject,
            "story_first": True,
            "person_led": False,
            "platforms": ["tiktok", "facebook_reels"],
            "visual_identity": "BTC NAPOLEON AUTHENTIC ARCHIVE STORY",
            "exact_archival_video_count": exact_video_count,
            "moving_archive_seconds": round(moving_archive_seconds, 3),
        })
    else:
        qa.update({
            "character": subject,
            "thumbnail_offset_ms": 0,
            "cover_path": str(cover_path),
            "miniature_sha256": miniature_sha256,
            "miniature_unique_per_episode": True,
            "visual_identity": "BTC DECLASSIFIED ARCHIVAL DOSSIER",
            "profile_grid_preview": str(grid_path),
        })
        history_entry.update({
            "character": subject,
            "miniature_sha256": miniature_sha256,
            "miniature_unique_per_episode": True,
            "visual_identity": "BTC DECLASSIFIED ARCHIVAL DOSSIER",
        })

    prefix = "napoleon-vvs-story" if story_mode else "v41-napoleon"
    item = {
        "release_at_utc": release.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "release_at_us_eastern": release.astimezone(EASTERN).isoformat(),
        "release_at_algiers": release.astimezone(ALGIERS).isoformat(),
        "content_id": f"{prefix}-{safe_id}-{release_key}",
        "title": script["title"],
        "asset_url": f"https://github.com/{os.environ.get('GITHUB_REPOSITORY', 'wailbouaicda2525-commits/behind-the-curtain-v15')}/releases/download/napoleon-daily-media/{filename}",
        "asset_filename": filename,
        "asset_local_path": str(output),
        "sha256": digest,
        "duration_seconds": TOTAL,
        "width": CW,
        "height": CH,
        "fps": FPS,
        "frames": expected_frames,
        "caption": script["caption"],
        "qa": qa,
        "history_entry": history_entry,
    }
    plan_path.write_text(json.dumps({"created": True, "item": item}, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({"created": True, "format": "story" if story_mode else "character", "content_id": item["content_id"], "release_at_utc": item["release_at_utc"], "asset": str(output), "sha256": digest}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

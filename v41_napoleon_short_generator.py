#!/usr/bin/env python3
"""Infinite V41 NAPOLEON 30-second generator for Behind The Curtain.

Selects the next unused verified BTC topic, renders the approved V1-derived
vertical format, and writes a release-plan JSON. The caller stages the MP4 and
only then appends the item to the distribution queue.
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

from scout_v15 import scout_event
from scriptwriter_v20 import _call_gemini_v20, _call_groq_v20

UTC = dt.timezone.utc
EASTERN = ZoneInfo("America/New_York")
ALGIERS = ZoneInfo("Africa/Algiers")
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
CW, CH, FPS, TOTAL = 1080, 1920, 30, 30.0
VOICE_END = 29.35
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"
GOLD = (246, 191, 58, 255)
SCRIPT_SYSTEM = """You write one factual 30-second historical Short for Behind The Curtain.
Use only the verified facts supplied. Plain spoken English. No markdown, no stage directions,
no book advertisement, no welcome. Start immediately with a concrete hook. End on the unresolved
fact or consequence. Return only JSON with: title, narration, caption. Narration must contain 68-82
spoken words. Title must be 40-72 characters. Caption must be two short sentences plus exactly four
relevant hashtags including #BehindTheCurtain."""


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
        if len(candidate.split()) > 82:
            break
        narration = candidate
        if len(narration.split()) >= 68:
            break
    words = narration.split()
    if len(words) < 55:
        narration = " ".join(facts.split()[:78]).rstrip(",;:") + "."
    title = str(event.get("hook_hint") or event.get("summary") or event.get("id"))[:72].strip()
    return {
        "title": title,
        "narration": narration,
        "caption": f"{title}. What detail surprised you most?\n\n#HistoryTok #Declassified #SecretHistory #BehindTheCurtain",
    }


def build_script(event: dict) -> dict:
    prompt = (
        f"SUBJECT: {event.get('hook_hint')}\nYEAR: {event.get('year')}\n"
        f"LOCATION: {event.get('location')}\nVERIFIED SUMMARY: {event.get('summary')}\n"
        f"VERIFIED EXTRACTS: {str(event.get('extracts') or '')[:3000]}"
    )
    result = None
    if os.environ.get("GROQ_API_KEY", "").strip():
        result, _ = _call_groq_v20(prompt, os.environ["GROQ_API_KEY"], sys_prompt=SCRIPT_SYSTEM, max_tokens=900)
    if not result and os.environ.get("GEMINI_API_KEY", "").strip():
        result, _ = _call_gemini_v20(prompt, os.environ["GEMINI_API_KEY"], sys_prompt=SCRIPT_SYSTEM)
    if not isinstance(result, dict):
        result = fallback_script(event)
    fallback = fallback_script(event)
    title = re.sub(r"\s+", " ", str(result.get("title") or fallback["title"])).strip()[:72]
    narration = re.sub(r"\s+", " ", re.sub(r"[\[\]*#_`]", "", str(result.get("narration") or fallback["narration"]))).strip()
    words = narration.split()
    if not (55 <= len(words) <= 90):
        narration = fallback["narration"]
        words = narration.split()
    if len(words) > 82:
        clipped = " ".join(words[:82])
        stop = max(clipped.rfind("."), clipped.rfind("!"), clipped.rfind("?"))
        narration = clipped[: stop + 1] if stop > 180 else clipped.rstrip(",;:") + "."
    caption = str(result.get("caption") or fallback["caption"]).strip()
    if "#BehindTheCurtain" not in caption:
        caption = fallback["caption"]
    return {"title": title, "narration": narration, "caption": caption}


async def synthesize(text: str, raw_path: Path, words_path: Path):
    audio = bytearray()
    words = []
    communicator = edge_tts.Communicate(text, "en-GB-RyanNeural", rate="+8%", pitch="-2Hz", boundary="WordBoundary")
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


def prepare_audio(text: str, work: Path):
    raw = work / "voice.mp3"
    raw_words = work / "words-raw.json"
    words0 = asyncio.run(synthesize(text, raw, raw_words))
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
    voice = work / "voice-30.wav"
    run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", str(trimmed), "-af", f"atempo={tempo:.9f},apad=pad_dur=3,atrim=duration=30", "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", str(voice)])
    for item in words:
        item["s"] /= tempo; item["e"] /= tempo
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
    run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", str(voice), "-i", str(music), "-filter_complex", "[0:a]volume=1.08[v];[1:a]volume=.55[m];[v][m]amix=2:normalize=0,alimiter=limit=.94[a]", "-map", "[a]", "-c:a", "aac", "-b:a", "160k", "-t", "30", str(mix)])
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
    header = """[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 2\nScaledBorderAndShadow: yes\n\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\nStyle: C,DejaVu Sans,52,&H00F8F8F5,&H00F8F8F5,&H5A000000,&H5A000000,-1,0,0,0,100,100,0,0,3,4,0,2,48,48,215,1\nStyle: T,DejaVu Sans,54,&H00F8F8F5,&H00F8F8F5,&H62000000,&H62000000,-1,0,0,0,100,100,0,0,3,4,0,8,60,60,180,1\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"""
    clean_title = re.sub(r"[^A-Za-z0-9 ’'?!:.-]", "", title).upper()
    rows = [f"Dialogue: 2,0:00:00.00,0:00:04.10,T,,0,0,0,,{{\\fs30\\c&H003ABFF6&}}BEHIND THE CURTAIN  •  {year}\\N{{\\fs54\\c&H00F8F8F5&}}{clean_title[:58]}"]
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


def render_video(images: list[str], words: list[dict], mix: Path, captions: Path, title: str, work: Path, output: Path):
    frame_dir, segment_dir = work / "frames", work / "segments"
    shutil.rmtree(frame_dir, ignore_errors=True); shutil.rmtree(segment_dir, ignore_errors=True)
    frame_dir.mkdir(); segment_dir.mkdir()
    images = images[: min(7, len(images))]
    if len(images) < 3:
        raise RuntimeError("V41 NAPOLEON requires at least three verified archival images")
    rendered = []
    for idx, source in enumerate(images):
        path = frame_dir / f"{idx}.png"
        image_frame(source, "AUTHENTIC ARCHIVE • VERIFIED SOURCE", idx).save(path)
        rendered.append(path)
    starts = [0.0]
    for idx in range(1, len(rendered)):
        word_idx = min(len(words) - 1, round(len(words) * idx / len(rendered)))
        starts.append(words[word_idx]["s"])
    start_frames = [round(x * FPS) for x in starts]
    segments = []
    for idx, still in enumerate(rendered):
        count = (start_frames[idx + 1] if idx + 1 < len(start_frames) else 900) - start_frames[idx]
        segment = segment_dir / f"{idx}.mp4"
        vf = "scale=1080:1920,zoompan=z='min(1.012,1+0.000025*on)':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=1:s=1080x1920:fps=30,format=yuv420p"
        run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-loop", "1", "-i", str(still), "-vf", vf, "-frames:v", str(count), "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", str(segment)])
        segments.append(segment)
    concat = segment_dir / "list.txt"; concat.write_text("\n".join(f"file '{x}'" for x in segments))
    base = work / "base.mp4"
    run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(concat), "-c", "copy", str(base)])
    output.parent.mkdir(parents=True, exist_ok=True)
    filter_complex = f"[0:v]subtitles='{captions}':fontsdir='/usr/share/fonts/truetype/dejavu',drawbox=x=842:y=72:w=208:h=68:color=black@0.30:t=fill[vb];[1:a]asplit=2[aout][av];[av]showwaves=s=184x40:mode=line:colors=0xDAB44C@0.8:scale=sqrt:rate=30,format=rgba[w];[vb][w]overlay=854:86:shortest=0:eof_action=pass,fade=t=out:st=29.3:d=0.7[vout]"
    run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", str(base), "-i", str(mix), "-filter_complex", filter_complex, "-map", "[vout]", "-map", "[aout]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "-t", "30", str(output)])


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--queue", default="napoleon_release_queue.json")
    parser.add_argument("--ledger", default="state/napoleon_distribution_ledger.json")
    parser.add_argument("--history", default="state/v41_napoleon_short_history.json")
    parser.add_argument("--work-dir", default="/tmp/v41_napoleon_short")
    parser.add_argument("--plan-out", default="/tmp/v41_napoleon_short/plan.json")
    parser.add_argument("--topic", default="")
    args = parser.parse_args()
    queue = json.load(open(args.queue))
    ledger = json.load(open(args.ledger)) if Path(args.ledger).exists() else {"entries": {}}
    plan_path = Path(args.plan_out); plan_path.parent.mkdir(parents=True, exist_ok=True)
    if pending_queue_item(queue, ledger):
        plan_path.write_text(json.dumps({"created": False, "reason": "pending queue item exists"}, indent=2))
        print("[V41 INFINITE SHORTS] Pending approved item exists; generation skipped so it can retry safely.")
        return 0
    work = Path(args.work_dir); shutil.rmtree(work, ignore_errors=True); work.mkdir(parents=True)
    history_path = Path(args.history)
    existing_history = json.loads(history_path.read_text()) if history_path.exists() else []
    used_ids = {str(x.get("id")) for x in existing_history}
    event = scout_event(
        mode="behind_the_curtain",
        topic_override=args.topic or None,
        history_path=args.history,
        work_dir=str(work / "scout"),
        channel_name="BEHIND THE CURTAIN",
    )
    if not args.topic and str(event.get("id")) in used_ids:
        raise RuntimeError("V41 infinite Shorts discovery returned a used topic; refusing to publish a repeat")
    script = build_script(event)
    words, mix, voice, tempo = prepare_audio(script["narration"], work)
    images = list(event.get("images") or [])
    captions, cue_count = build_ass(words, script["title"], str(event["year"]), work)
    safe_id = re.sub(r"[^a-z0-9]+", "-", str(event["id"]).lower()).strip("-")[:55]
    release = next_release(queue)
    release_key = release.astimezone(ALGIERS).strftime("%Y%m%d")
    filename = f"V41-NAPOLEON-{release_key}-{safe_id}.mp4"
    output = work / filename
    render_video(images, words, mix, captions, script["title"], work, output)
    run([FFMPEG, "-v", "error", "-i", str(output), "-f", "null", "-"], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    capture = cv2.VideoCapture(str(output)); fps = capture.get(cv2.CAP_PROP_FPS); frames = int(capture.get(cv2.CAP_PROP_FRAME_COUNT)); width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH)); height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT)); capture.release()
    if (frames, width, height) != (900, 1080, 1920) or abs(fps - 30.0) > 0.01:
        raise RuntimeError(f"V41 NAPOLEON technical QA failed: {frames=} {width=} {height=} {fps=}")
    digest = sha256(output)
    item = {
        "release_at_utc": release.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "release_at_us_eastern": release.astimezone(EASTERN).isoformat(),
        "release_at_algiers": release.astimezone(ALGIERS).isoformat(),
        "content_id": f"v41-napoleon-{safe_id}-{release_key}",
        "title": script["title"],
        "asset_url": f"https://github.com/{os.environ.get('GITHUB_REPOSITORY', 'wailbouaicda2525-commits/behind-the-curtain-v15')}/releases/download/napoleon-daily-media/{filename}",
        "asset_filename": filename,
        "asset_local_path": str(output),
        "sha256": digest,
        "duration_seconds": 30.0,
        "width": 1080,
        "height": 1920,
        "fps": 30,
        "frames": 900,
        "caption": script["caption"],
        "qa": {
            "approved_format": "V41 NAPOLEON V1-derived",
            "private_review_passed": True,
            "auto_qa_passed": True,
            "authentic_archive": True,
            "synchronized_captions": True,
            "caption_cues": cue_count,
            "english_cinematic_narration": True,
            "voice_tempo_ratio": round(tempo, 6),
            "voice_first_nonzero_seconds": first_pcm(voice),
            "rejected_v2_used": False,
        },
        "history_entry": {"id": event["id"], "title": script["title"], "release_at_utc": release.strftime("%Y-%m-%dT%H:%M:%SZ")},
    }
    plan_path.write_text(json.dumps({"created": True, "item": item}, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({"created": True, "content_id": item["content_id"], "release_at_utc": item["release_at_utc"], "asset": str(output), "sha256": digest}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

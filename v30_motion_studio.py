#!/usr/bin/env python3
"""
================================================================================
  V30+ NETFLIX / VOX MOTION STUDIO (Cold-Open + Redaction Peel + 1962 Radio SFX)
================================================================================
Installed in behind-the-curtain-v15 & history-unsealed-v15:
  1. 12-Second Blazing Cold-Open Shock Hook (inserted at 00:00 before Chapter 1)
  2. Animated Classified Document Reveal:
       - Black redaction censor bars peel left-to-right smoothly at 24fps
       - Translucent yellow highlighter sweeps across the critical evidence quote
       - Tilted crimson DECLASSIFIED / UNSEALED stamp slams onto the memo
  3. Dual-Voice 1962 Archival Radio/Tape Soundstage (contrasting voice + FFmpeg
     bandpass 360Hz-2850Hz + warm tape compression & subtle room echo)
  4. Top Netflix-style Chapter Progress HUD + -14 LUFS broadcast mastering!
================================================================================
"""

import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

BASE_DIR = Path(__file__).resolve().parent
FFMPEG = shutil.which("ffmpeg") or "ffmpeg"


def _load_font(names: List[str], size: int) -> ImageFont.FreeTypeFont:
    for name in names:
        for d in (BASE_DIR / "fonts", Path("/usr/share/fonts/truetype/dejavu"), Path("/usr/share/fonts/truetype/liberation")):
            p = d / name
            if p.exists():
                try:
                    return ImageFont.truetype(str(p), size)
                except Exception:
                    pass
    return ImageFont.load_default()


def _cover_crop(img: Image.Image, W: int, H: int) -> Image.Image:
    iw, ih = img.size
    sc = max(W / max(1, iw), H / max(1, ih))
    nw, nh = int(round(iw * sc)), int(round(ih * sc))
    r = img.resize((nw, nh), Image.Resampling.LANCZOS)
    return r.crop(((nw - W) // 2, (nh - H) // 2, (nw - W) // 2 + W, (nh - H) // 2 + H))


def apply_1962_radio_filter(in_mp3: str, out_m4a: str, target_dur: float) -> str:
    """Process contrasting secondary voice through authentic 1962 archival radio/tape bandpass + cinema low drone."""
    cmd = [
        FFMPEG, "-y",
        "-i", in_mp3,
        "-f", "lavfi", "-t", f"{target_dur:.2f}",
        "-i", "anoisesrc=color=pink:amplitude=0.012:sample_rate=48000",
        "-filter_complex",
        (
            "[0:a]aresample=48000,highpass=f=360,lowpass=f=2900,"
            "acompressor=threshold=-20dB:ratio=4.5:attack=5:release=90,"
            "aecho=0.82:0.72:26:0.20,volume=1.35[vox];"
            "[1:a]highpass=f=220,lowpass=f=1800,volume=0.45[tape];"
            "[vox][tape]amix=inputs=2:duration=first:dropout_transition=0.2,"
            f"apad=whole_dur={target_dur:.2f},afade=t=in:st=0:d=0.15,afade=t=out:st={max(0.2, target_dur-0.35):.2f}:d=0.35,"
            "loudnorm=I=-14:TP=-1.5:LRA=11[aout]"
        ),
        "-map", "[aout]",
        "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2",
        out_m4a,
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return out_m4a


def render_v30_cold_open_16x9(
    dossier: dict,
    doc_script: dict,
    cfg: dict,
    work_dir: str,
    synthesize_fn,
) -> Tuple[str, float, str]:
    """
    Renders a ~10-12s blazing 1920x1080 @ 24fps Netflix/Vox Cold-Open Hook:
      - Fast-cut archival photography backdrop with zoom
      - Animated classified dossier card with peeling black redaction bars
      - Sweeping translucent yellow highlighter over the critical evidence line
      - Tilted crimson DECLASSIFIED / UNSEALED stamp slam
      - Contrasting 2nd voice filtered through 1962 archival radio bandpass!
    Returns: (out_mp4, actual_dur_sec, spoken_text)
    """
    os.makedirs(work_dir, exist_ok=True)
    is_btc = (cfg.get("mode") == "behind_the_curtain")
    # Contrasting 2nd voice for high-impact Cold-Open tape reveal!
    sec_voice = "en-US-AndrewNeural" if is_btc else "en-GB-RyanNeural"

    hook_hint = (dossier.get("hook_hint") or doc_script.get("video_title") or "This file was buried for decades.").strip()
    climax_sub = ""
    if doc_script.get("chapters"):
        climax_sub = doc_script["chapters"][0].get("hook_top") or ""
    year_s = str(dossier.get("year") or "")
    loc_s = str(dossier.get("location") or "").upper()

    # Check if Winner-Clone Flywheel supplied a custom 12s cold-open script!
    spoken_txt = (
        f"Declassified file, {year_s}. {hook_hint}. "
        f"What really happened behind closed doors was buried for decades — until now."
    )
    spoken_txt = re.sub(r"\s+", " ", spoken_txt).strip()

    raw_mp3 = os.path.join(work_dir, "cold_open_raw.mp3")
    vdur, _ = synthesize_fn(spoken_txt, raw_mp3, voice=sec_voice, rate="+6%", pitch="-2Hz")
    FPS = 24
    raw_dur = max(7.5, min(14.0, vdur + 0.9))
    n_frames = int(round(raw_dur * FPS))
    actual_dur = n_frames / float(FPS)

    radio_m4a = os.path.join(work_dir, "cold_open_radio1962.m4a")
    apply_1962_radio_filter(raw_mp3, radio_m4a, actual_dur)

    # Prepare up to 3 fast-cut archival photo backgrounds
    W, H = 1920, 1080
    bg_frames: List[Image.Image] = []
    for img_p in (dossier.get("images") or [])[:3]:
        if img_p and os.path.exists(img_p):
            try:
                im = _cover_crop(Image.open(img_p).convert("RGB"), W + 160, H + 90)
                im = ImageEnhance.Contrast(im).enhance(1.22)
                im = ImageEnhance.Brightness(im).enhance(0.45)
                bg_frames.append(im)
            except Exception:
                pass
    if not bg_frames:
        bg_frames.append(Image.new("RGB", (W + 160, H + 90), (14, 18, 28)))

    # Pre-build aged paper classified memo card (1340 x 520)
    card_w, card_h = 1340, 520
    memo_base = Image.new("RGBA", (card_w, card_h), (242, 234, 214, 246))
    mdr = ImageDraw.Draw(memo_base)
    mdr.rectangle([14, 14, card_w - 14, card_h - 14], outline=(42, 36, 30, 170), width=3)
    f_mono_sm = _load_font(["JetBrainsMono-Bold.ttf", "Montserrat-Bold.ttf", "DejaVuSans-Bold.ttf"], 24)
    f_mono_lg = _load_font(["Montserrat-Black.ttf", "Montserrat-Bold.ttf", "DejaVuSans-Bold.ttf"], 46)
    f_stamp = _load_font(["Montserrat-Black.ttf", "DejaVuSans-Bold.ttf"], 64)

    hdr_label = "CIA INTELLIGENCE BRIEF // EYES ONLY" if is_btc else "HISTORICAL ARCHIVE // UNSEALED RECORD"
    mdr.text((54, 42), hdr_label, font=f_mono_sm, fill=(178, 28, 34, 255))
    mdr.text((card_w - 54, 42), f"DATE: {year_s} // {loc_s[:22]}", font=f_mono_sm, fill=(65, 58, 48, 240), anchor="ra")
    mdr.line([(54, 84), (card_w - 54, 84)], fill=(42, 36, 30, 180), width=2)

    # Wrap evidence headline cleanly onto 3 lines inside the memo
    words = hook_hint.upper().split()
    lines: List[str] = []
    cur = ""
    for w in words:
        cand = (cur + " " + w).strip()
        if mdr.textlength(cand, font=f_mono_lg) <= card_w - 140:
            cur = cand
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    lines = lines[:3] or ["CLASSIFIED ARCHIVE REVEALED"]

    # Stamp layer (prepared once)
    stamp_im = Image.new("RGBA", (620, 170), (0, 0, 0, 0))
    sdr = ImageDraw.Draw(stamp_im)
    sdr.rounded_rectangle([10, 10, 610, 160], radius=16, outline=(196, 22, 30, 235), width=10)
    sdr.text((310, 85), "DECLASSIFIED" if is_btc else "UNSEALED", font=f_stamp, fill=(196, 22, 30, 235), anchor="mm")
    stamp_rot = stamp_im.rotate(-12, expand=True, resample=Image.Resampling.BICUBIC)

    # Stream raw RGB24 frames directly into FFmpeg (fast & zero temp PNG bloat!)
    out_mp4 = os.path.join(work_dir, "v30_cold_open_16x9.mp4")
    proc = subprocess.Popen(
        [
            FFMPEG, "-y",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "pipe:0",
            "-i", radio_m4a,
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2",
            "-shortest", "-movflags", "+faststart",
            out_mp4,
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    f_top_hud = _load_font(["Montserrat-Bold.ttf", "DejaVuSans-Bold.ttf"], 24)
    line_ys = [138, 224, 310]
    for fi in range(n_frames):
        t = fi / float(FPS)
        prog = fi / max(1.0, n_frames - 1)

        # Fast-cut archival photo every ~3.2s with subtle Ken Burns push-in
        bg_idx = int(t // 3.2) % len(bg_frames)
        bg_src = bg_frames[bg_idx]
        zoom_px = int((t % 3.2) * 18)
        bg = bg_src.crop((zoom_px, int(zoom_px * 0.56), zoom_px + W, int(zoom_px * 0.56) + H)).convert("RGBA")

        # Compose animated classified memo
        card = memo_base.copy()
        cdr = ImageDraw.Draw(card)

        for li, ln in enumerate(lines):
            ly = line_ys[li]
            lw = int(cdr.textlength(ln, font=f_mono_lg))
            # Sweeping golden yellow highlighter on line 1 & line 2!
            hl_start = 0.22 + li * 0.16
            hl_p = max(0.0, min(1.0, (prog - hl_start) / 0.18))
            if hl_p > 0.0:
                hl_w = int((lw + 24) * hl_p)
                hl_ov = Image.new("RGBA", (card_w, card_h), (0, 0, 0, 0))
                hdr_hl = ImageDraw.Draw(hl_ov)
                hdr_hl.rectangle([50, ly + 4, 50 + hl_w, ly + 56], fill=(252, 214, 52, 138))
                card = Image.alpha_composite(card, hl_ov)
                cdr = ImageDraw.Draw(card)

            # Crisp typewriter text
            cdr.text((58, ly), ln, font=f_mono_lg, fill=(22, 20, 18, 255))

            # Animated Black Redaction Bar peeling left-to-right!
            peel_start = 0.08 + li * 0.14
            peel_p = max(0.0, min(1.0, (prog - peel_start) / 0.16))
            if peel_p < 1.0:
                rx0 = 54 + int((lw + 26) * peel_p)
                rx1 = 54 + lw + 26
                if rx1 > rx0:
                    cdr.rectangle([rx0, ly - 2, rx1, ly + 58], fill=(14, 14, 18, 255))

        # Bottom memo evidence bar
        cdr.text((58, 435), f"ARCHIVE RECORD // {cfg.get('channel_name', 'UNSEALED').upper()} V30", font=f_mono_sm, fill=(92, 82, 68, 220))

        # Tilted Crimson Stamp slam at progress >= 0.62
        if prog >= 0.62:
            slam_p = min(1.0, (prog - 0.62) / 0.07)
            sc_s = 1.35 - 0.35 * slam_p
            sw = max(10, int(stamp_rot.width * sc_s))
            sh = max(10, int(stamp_rot.height * sc_s))
            st_cur = stamp_rot.resize((sw, sh), Image.Resampling.BILINEAR)
            card.alpha_composite(st_cur, (card_w - sw - 54, card_h - sh - 26))

        # Place card centered cleanly on 1920x1080 frame
        cx = (W - card_w) // 2
        cy = (H - card_h) // 2 + 12
        bg.alpha_composite(card, (cx, cy))

        # Top V30 Cold-Open REC indicator & progress bar
        fdr = ImageDraw.Draw(bg)
        blink_on = (fi // 12) % 2 == 0
        if blink_on:
            fdr.ellipse([66, 52, 86, 72], fill=(232, 32, 38, 255))
        fdr.text((100, 48), "AUDIO ARCHIVE // COLD-OPEN PREVIEW", font=f_top_hud, fill=(242, 244, 248, 235))
        fdr.rectangle([0, H - 10, int(W * prog), H], fill=(248, 206, 76, 255))

        proc.stdin.write(bg.convert("RGB").tobytes())

    proc.stdin.close()
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"v30_motion_studio FFmpeg exited with {rc}")

    print(f"[V30 COLD-OPEN OK] {out_mp4} ({actual_dur:.1f}s | Redaction Peel + Highlighter + 1962 Radio Voice!)", flush=True)
    return out_mp4, actual_dur, spoken_txt

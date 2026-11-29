#!/usr/bin/env python3
"""
fb_reels_v42_autopilot.py — V42 CINEMA FACEBOOK REELS ONLY ENGINE (ZERO YouTube Shorts!)
Designed for Behind The Curtain & History Unsealed Facebook Pages:
  - 100% Facebook Reels ONLY (0 YouTube uploads, 0 YouTube API quota burned!)
  - 5 bespoke 9:16 8K photorealistic FLUX.1/SD-3.5 AI story scenes + real moving archival footage
  - Custom AI-backed 9:16 Reel Cover + 3D Amazon Book Promo Outro
  - Zero-URL main caption + custom viral debate question + Auto First Comment with BOTH Amazon Books
    (auto-detects Book 1's Nov 30 - Dec 1 PST $0.00 FREE 48h Kindle Promo!)
  - Anti-bot random human timing jitter + persistent deduplication (state/fb_reels_history.json)
"""
from __future__ import annotations

import argparse
import json
import os
import random
import time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from scout_v15 import scout_event
from scriptwriter_v20 import write_script_v20
from video_scout_v20 import scout_real_videos_v20
from voice_engine_v15 import synthesize_voice_v15, mix_cinema_audio_v15
from renderer_v20_cinema import render_v20_cinema, pick_best_thumb_photos, generate_v21_shorts_thumbnail
from uploader_v15 import send_telegram
from publisher_facebook_v21 import upload_fb_reel, comment_on_fb_video, fb_is_configured
import thumbnail_v40_idea1 as v41_mod

HIST_PATH = Path("state/fb_reels_history.json")
PROMO_WINDOWS = {
    "book1": ("2026-11-30", "2026-12-01"),
}


def is_book1_free_promo_now() -> bool:
    try:
        today_pst = datetime.now(ZoneInfo("America/Los_Angeles")).strftime("%Y-%m-%d")
    except Exception:
        today_pst = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    start, end = PROMO_WINDOWS["book1"]
    return start <= today_pst <= end


def build_fb_first_comment(cfg: dict) -> str:
    is_btc = (cfg.get("mode") == "behind_the_curtain")
    if is_book1_free_promo_now():
        return (
            "🔥 LIMITED 48-HOUR FREE KINDLE EVENT ($0.00 TODAY — NOV 30 & DEC 1 ONLY!):\n"
            "📕 Download THE DECLASSIFIED VAULT FREE on Amazon Kindle ($0.00, regularly $8.99):\n"
            "👉 https://www.amazon.com/dp/B0H5BZFQQS\n"
            "📖 Full-Color Collector's Paperback Edition ($22.99 Prime):\n"
            "👉 https://www.amazon.com/dp/B0HT8718HT\n\n"
            "📘 Companion Volume — HISTORY UNSEALED (86 Full-Color Pages, Kindle / FREE with KU):\n"
            "👉 https://www.amazon.com/dp/B0GYB2WDDW"
        )
    if is_btc:
        return (
            "📚 Read all 25 illustrated declassified files in our Official Collector's Books on Amazon:\n\n"
            "📕 THE DECLASSIFIED VAULT (86 Full-Color Pages • Paperback $22.99 & Kindle $8.99 / Free KU):\n"
            "👉 https://www.amazon.com/dp/B0HT8718HT\n\n"
            "📘 HISTORY UNSEALED (25 Hidden Turning Points • Kindle $8.99 / Free KU):\n"
            "👉 https://www.amazon.com/dp/B0GYB2WDDW"
        )
    return (
        "📚 Explore all 25 illustrated historical dossiers in our Official Collector's Books on Amazon:\n\n"
        "📘 HISTORY UNSEALED (86 Full-Color Pages • Kindle $8.99 / Free KU):\n"
        "👉 https://www.amazon.com/dp/B0GYB2WDDW\n\n"
        "📕 THE DECLASSIFIED VAULT (Cold War, CIA & KGB Files • Paperback $22.99 & Kindle $8.99):\n"
        "👉 https://www.amazon.com/dp/B0HT8718HT"
    )


def build_fb_clean_caption(cfg: dict, ev: dict, script: dict) -> str:
    debate = str(script.get("fb_debate_question") or "").strip()
    if not debate:
        debate = "Would you have kept this secret buried, or revealed the truth? Comment YES or NO below! 👇"
    raw_tags = [t.strip() for t in str(cfg.get("hashtags", "")).split() if t.strip() and t.lower() != "#shorts"]
    raw_tags.extend(["#FacebookReels", "#TrueHistory", "#DeclassifiedHistory"])
    tags_str = " ".join(dict.fromkeys(raw_tags))[:220]
    nar_teaser = str(script.get("narration") or "").strip()
    if len(nar_teaser) > 420:
        nar_teaser = nar_teaser[:417].rsplit(" ", 1)[0] + "..."
    promo_cta = (
        "🔥 48H FREE KINDLE EVENT ($0.00 TODAY ONLY — NOV 30 & DEC 1): Search 'The Declassified Vault' on Amazon Kindle! 📚"
        if is_book1_free_promo_now()
        else "📚 Official Illustrated Books on Amazon: Search 'The Declassified Vault' & 'History Unsealed' (or tap our Page Bio)!"
    )
    return (
        f"{script['title']}\n\n"
        f"📍 {ev.get('display_date', '')} • {ev.get('location', '')}\n\n"
        f"{nar_teaser}\n\n"
        f"💬 {debate}\n"
        f"{promo_cta}\n\n"
        f"{tags_str}"
    )[:2000]


def main() -> int:
    cfg = json.load(open("channel_config.json", encoding="utf-8"))
    ap = argparse.ArgumentParser()
    ap.add_argument("--topic", default="", help="Optional topic override")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--jitter-max-sec", type=int, default=0, help="Random anti-bot delay in seconds")
    ap.add_argument("--out-mp4", default="/tmp/v42_fb_reel/fb_reel_v42.mp4")
    ap.add_argument("--qa-out", default="/tmp/v42_fb_reel/fb_reel_v42_qa.jpg")
    args = ap.parse_args()

    dry = args.dry_run or (os.environ.get("DRY_RUN", "false").lower() == "true")
    now = datetime.now(timezone.utc)
    warmup_slot = os.environ.get("FB_WARMUP_SLOT", "").strip()
    try:
        daily_cap = max(0, int(os.environ.get("FB_WARMUP_DAILY_CAP", "0") or 0))
    except ValueError:
        daily_cap = 0

    if not dry:
        first_date = os.environ.get("FACEBOOK_REELS_FIRST_DATE_UTC", "2026-11-30").strip()
        try:
            first_day = datetime.strptime(first_date, "%Y-%m-%d").date()
        except ValueError as exc:
            raise RuntimeError(f"Invalid FACEBOOK_REELS_FIRST_DATE_UTC={first_date!r}") from exc
        if now.date() < first_day:
            raise RuntimeError(f"[FB WARM-UP HOLD] First publication date is {first_day}; today is {now.date()}")

        existing = json.load(open(HIST_PATH, encoding="utf-8")) if HIST_PATH.exists() else []
        today_rows = [r for r in existing if r.get("date") == now.strftime("%Y-%m-%d")]
        if warmup_slot and any(r.get("warmup_slot") == warmup_slot for r in today_rows):
            print(f"[FB WARM-UP GUARD] Slot {warmup_slot} already published today — clean no-op.", flush=True)
            return 0
        if daily_cap and len(today_rows) >= daily_cap:
            print(f"[FB WARM-UP GUARD] Daily cap {daily_cap} already reached — clean no-op.", flush=True)
            return 0

    if args.jitter_max_sec > 0 and not dry:
        delay = random.randint(90, max(120, args.jitter_max_sec))
        print(f"[FB WARM-UP JITTER] Waiting {delay}s for organic human cadence...", flush=True)
        time.sleep(delay)

    if not dry and not fb_is_configured():
        print("[FB REEL V42] Missing FB_PAGE_ID / FB_PAGE_ACCESS_TOKEN secrets — aborting cleanly.", flush=True)
        return 1

    work_dir = os.path.dirname(os.path.abspath(args.out_mp4))
    os.makedirs(work_dir, exist_ok=True)
    os.makedirs("state", exist_ok=True)

    print(f"=== {cfg['channel_name']} [V42 FB REEL WARM-UP] — {now.strftime('%Y-%m-%d %H:%M UTC')} (dry={dry}) ===", flush=True)

    ev = scout_event(
        mode=cfg["mode"],
        month=now.month,
        day=now.day,
        topic_override=args.topic or None,
        history_path=str(HIST_PATH),
        work_dir=work_dir,
        channel_name=cfg["channel_name"],
    )

    script = write_script_v20(ev, target_mode="fb_cinema_reel")

    v41_dir = Path(work_dir) / f"v42_ai_scenes_{abs(hash(ev.get('title', ''))) % 100000}"
    try:
        v41_scenes = v41_mod.generate_v41_story_scenes(ev, script, v41_dir, vertical=True, count=5)
    except Exception as _ae:
        print(f"[V42 AI SCENES WARN] {_ae}", flush=True)
        v41_scenes = []
    if v41_scenes:
        ev["v41_ai_scenes"] = v41_scenes
        print(f"[V42 VISUALS] Locked {len(v41_scenes)}/5 bespoke 9:16 8K photorealistic AI scenes!", flush=True)

    video_clips = scout_real_videos_v20(ev, script, work_dir=work_dir, vertical=True, target_clips=4, dur_sec=8.0)

    voice_mp3 = os.path.join(work_dir, "voice_fb_v42.mp3")
    audio_m4a = os.path.join(work_dir, "audio_fb_v42.m4a")
    voice_dur, words = synthesize_voice_v15(
        script["narration"],
        voice_mp3,
        voice=cfg["voice"],
        rate=cfg.get("voice_rate", "+2%"),
        pitch=cfg.get("voice_pitch", "-2Hz"),
    )

    speech_off = 0.45
    total_dur = min(78.0, max(54.0, round(speech_off + voice_dur + 4.55, 2)))
    b = [0.0, 0.22, 0.44, 0.64, 0.82, 1.0]
    sfx_plan = [
        (0.10, "braaam", 0.46, 0.50),
        (total_dur * 0.10, "dive", 0.34, 0.50),
        (total_dur * 0.16, "sonar", 0.30, 0.56),
        (total_dur * b[1] - 0.18, "whoosh", 0.36, 0.50),
        (total_dur * (b[1] + 0.095), "shutter", 0.38, 0.52),
        (total_dur * (b[1] + 0.15), "stamp", 0.44, 0.58),
        (total_dur * b[2] - 0.18, "whoosh", 0.36, 0.50),
        (total_dur * (b[2] + 0.05), "paper", 0.34, 0.46),
        (total_dur * (b[2] + 0.11), "paper", 0.28, 0.54),
        (total_dur * b[3] - 0.18, "whoosh", 0.36, 0.50),
        (total_dur * (b[3] + 0.085), "glitch", 0.34, 0.50),
        (total_dur * b[4] - 0.18, "whoosh", 0.36, 0.50),
        (total_dur * b[4] + 0.08, "braaam", 0.36, 0.50),
        (max(1.0, total_dur - 4.2), "shutter", 0.36, 0.50),
    ]
    env30, spec30 = mix_cinema_audio_v15(
        voice_mp3, total_dur, speech_off, audio_m4a,
        seed=ev["year"] * 19 + now.day, sfx_plan=sfx_plan,
    )

    render_v20_cinema(
        ev, script, voice_dur, words, audio_m4a, env30, spec30,
        args.out_mp4,
        video_clips=video_clips,
        vertical=True,
        qa_out=args.qa_out,
        show_outro=True,
        show_midroll_ad=True,
        max_dur=78.0,
        min_dur=54.0,
    )

    t_hero, t_sec = pick_best_thumb_photos(ev.get("images", []))
    if v41_scenes:
        t_hero = v41_scenes[0]
        t_sec = v41_scenes[1] if len(v41_scenes) > 1 else t_sec
    reel_cover = os.path.join(work_dir, "fb_reel_v42_cover.jpg")
    if t_hero:
        generate_v21_shorts_thumbnail(
            t_hero, t_sec, cfg["channel_name"],
            script.get("thumb_white", script["hook_top"]),
            script.get("thumb_red", str(ev["year"])),
            script.get("thumb_stamp", "CIA ARCHIVE" if cfg["mode"] == "behind_the_curtain" else "UNSEALED"),
            reel_cover,
            center_pill=script.get("thumb_pill") or str(ev["year"]),
            teaser=script.get("hook_teaser") or script.get("hook_sub"),
        )
    else:
        reel_cover = None

    fb_caption = build_fb_clean_caption(cfg, ev, script)
    fb_comment = build_fb_first_comment(cfg)

    if dry:
        print(f"[DRY RUN V42 FB REEL] Title={script['title']} | Dur={total_dur:.1f}s | AI_Scenes={len(v41_scenes)}", flush=True)
        return 0

    fb_vid = upload_fb_reel(args.out_mp4, script["title"], fb_caption, thumb_path=reel_cover)
    if not fb_vid:
        raise RuntimeError("Facebook Reel upload returned no video id; warm-up pointer will not advance")
    comment_id = None  # Reels-only policy: no separate engagement post is created.

    hist = json.load(open(HIST_PATH, encoding="utf-8")) if HIST_PATH.exists() else []
    hist.append({
        "id": ev["id"],
        "date": now.strftime("%Y-%m-%d"),
        "utc": now.strftime("%H:%M"),
        "warmup_slot": warmup_slot,
        "title": script["title"],
        "fb_reel_id": fb_vid,
        "fb_comment_id": comment_id,
        "ai_scenes": len(v41_scenes),
        "duration_s": round(total_dur, 1),
    })
    json.dump(hist[-3000:], open(HIST_PATH, "w", encoding="utf-8"), indent=2)

    send_telegram(
        f"📘🎬 <b>{cfg['channel_name']} — V42 CINEMA FB REEL LIVE!</b>\n"
        f"🔥 <b>{script['title']}</b>\n"
        f"🎨 8K AI Scenes: {len(v41_scenes)}/5 | Archival Clips: {len(video_clips)} | Dur: {total_dur:.0f}s\n"
        f"💬 First Comment (Amazon Books): {'✅ Posted' if comment_id else '⚠️ Pending'}\n"
        f"📺 YouTube Shorts: 0 (Pure Long-Form Protected!)\n"
        f"🆔 FB Reel ID: <code>{fb_vid}</code>"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

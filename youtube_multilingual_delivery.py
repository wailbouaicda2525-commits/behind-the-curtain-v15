"""Bridge the BTC publisher to the tested multilingual dubbing engine.

English remains the master (8 languages total). A YouTube upload receives localized SEO
and caption tracks; each of seven translated voices is time-fitted, mixed, and muxed into a
same-picture MP4 package. YouTube still requires the owner to attach alternate-audio files
in Studio because its public Data API does not expose audio-track upload.
"""
from __future__ import annotations

import json
from pathlib import Path


def prepare_language_assets(item: dict, workdir: Path, youtube_id: str, yt=None, media_upload_cls=None) -> dict:
    """Generate/push localized SEO + captions and prepare seven upload-ready dubbed MP4s."""
    from seo_dubbing_v26 import TARGET_LANGS, package, run_seo_dubbing

    qa = item.get("qa") or {}
    narration = str(qa.get("narration") or "").strip()
    words = qa.get("voice_word_timings") or []
    if not narration or len(words) < 2:
        return {"status": "skipped", "reason": "English narration word timings are missing"}

    # The shared video is the exact English master (with unchanged imagery). Probe its
    # actual duration rather than assuming the base story length when a book end-card exists.
    video = Path(item.get("asset_local_path") or "")
    if not video.exists():
        # The publisher passes its already-validated media path through the QA payload.
        video = Path(str(qa.get("youtube_master_path") or ""))
    if not video.exists():
        return {"status": "skipped", "reason": "local YouTube master video is unavailable"}
    import cv2
    cap = cv2.VideoCapture(str(video))
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 30)
    frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    cap.release()
    total_dur = frames / fps if frames and fps else float(item.get("duration_seconds") or 72)
    speech_dur = max(float(row.get("e", 0)) for row in words)
    if speech_dur <= 0:
        return {"status": "skipped", "reason": "English voice duration could not be measured"}

    workdir.mkdir(parents=True, exist_ok=True)
    script = {"title": str(item.get("title") or "Behind The Curtain"), "narration": narration}
    event = {"display_date": "", "location": str(qa.get("story_topic") or ""),
             "description": str(item.get("youtube_description") or item.get("caption") or "")}
    manifest = run_seo_dubbing(
        script=script,
        ev=event,
        work_dir=workdir,
        master_mp4=str(video),
        english_voice_dur=speech_dur,
        total_dur=total_dur,
        words=words,
        speech_off=float(qa.get("speech_off_seconds") or 0.0),
        video_id=youtube_id,
        langs=TARGET_LANGS,
        enabled=True,
        do_dub=True,
        do_captions=True,
        mux_mp4=True,
    )
    zip_path = package(workdir)
    manifest_path = workdir / "dubbing" / "dub_manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest["package_zip"] = zip_path
    manifest["dub_tracks_attached"] = False
    manifest["note"] = "Translated title/description and captions are uploaded. Dub MP4s are ready; attach the audio tracks in YouTube Studio → Subtitles → Add language → Audio."
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {
        "status": "prepared",
        "languages": ["en", *TARGET_LANGS],
        "localized_metadata": manifest.get("pushed_localizations", []),
        "caption_tracks": manifest.get("pushed_captions", []),
        "dubbed_video_files": [v.get("mp4") for v in (manifest.get("dubs") or {}).values() if v.get("mp4")],
        "dub_audio_files": [v.get("mp3") for v in (manifest.get("dubs") or {}).values() if v.get("mp3")],
        "dub_tracks_attached": False,
        "package_zip": zip_path,
        "manifest": str(manifest_path),
    }

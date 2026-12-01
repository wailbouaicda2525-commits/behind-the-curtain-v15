import sys
from pathlib import Path
from unittest import mock

import youtube_multilingual_delivery as delivery
import seo_dubbing_v26 as engine


def test_eight_languages_include_english_master_and_seven_selected_dubs():
    assert set(engine.TARGET_LANGS) == {"fr", "es", "de", "pt", "it", "ar", "ru"}
    assert len(engine.TARGET_LANGS) + 1 == 8
    assert "en" == engine.ORIGINAL_LANGUAGE
    assert engine.LANGUAGES["pt"]["yt"] == "pt-BR"


def test_tempo_fits_are_bounded_and_ffmpeg_chain_is_valid():
    assert engine.atempo_for(12, 10) == 1.2
    assert engine.atempo_for(8, 10) == 0.8
    assert engine.atempo_for(30, 10) == engine.ATEMPO_MAX
    assert engine.ffmpeg_atempo_chain(3).count("atempo") == 2


def test_translated_captions_reuse_master_word_timing():
    words = [{"w": "In", "s": 0.4, "e": 0.6}, {"w": "1962", "s": 0.6, "e": 1.0},
             {"w": "the", "s": 1.0, "e": 1.2}, {"w": "test", "s": 1.2, "e": 1.6}]
    segments = engine.segments_from_words(words, "En 1962, l'essai commence.", speech_off=0)
    srt = engine.build_srt(segments, total_dur=72)
    assert segments and segments[0]["start"] >= 0.4
    assert "1962" in srt and "-->" in srt
    assert all(segments[i]["end"] <= segments[i + 1]["start"] + 1e-6 for i in range(len(segments)-1))


def test_bridge_passes_full_source_timing_to_eight_language_engine(tmp_path, monkeypatch):
    qa = {"narration": "A sourced story.", "voice_word_timings": [{"w": "A", "s": 0.2, "e": 0.4},
          {"w": "story.", "s": 0.4, "e": 68.8}], "speech_off_seconds": 0, "story_topic": "Test"}
    video = tmp_path / "master.mp4"
    video.write_bytes(b"local-video")
    fake_cv2 = mock.MagicMock()
    fake_cap = fake_cv2.VideoCapture.return_value
    fake_cap.get.side_effect = [30.0, 2160]
    monkeypatch.setitem(sys.modules, "cv2", fake_cv2)
    manifest = {"seo": {x: {} for x in engine.TARGET_LANGS},
                "dubs": {x: {"ok": True, "mp4": f"{x}.mp4", "mp3": f"{x}.mp3"} for x in engine.TARGET_LANGS},
                "subtitles": {x: f"{x}.srt" for x in engine.TARGET_LANGS},
                "pushed_localizations": list(engine.TARGET_LANGS),
                "pushed_captions": list(engine.TARGET_LANGS)}
    with mock.patch.object(engine, "run_seo_dubbing", return_value=manifest) as run, \
         mock.patch.object(engine, "package", return_value=str(tmp_path / "dubbing.zip")):
        result = delivery.prepare_language_assets({"asset_local_path": str(video), "duration_seconds": 72,
             "title": "A story", "qa": qa}, tmp_path / "assets", "video-id")
    kwargs = run.call_args.kwargs
    assert kwargs["english_voice_dur"] == 68.8
    assert kwargs["total_dur"] == 72
    assert kwargs["video_id"] == "video-id"
    assert kwargs["mux_mp4"] is True and kwargs["do_dub"] is True
    assert result["languages"] == ["en", *engine.TARGET_LANGS]
    assert len(result["dubbed_video_files"]) == 7
    assert result["dub_tracks_attached"] is False

import json
from pathlib import Path
from unittest import mock

import youtube_multilingual_delivery as delivery


def test_eight_language_set_includes_russian_not_japanese():
    assert set(delivery.LANGUAGES) == {"fr", "es", "de", "pt", "it", "ar", "ru"}
    assert len(delivery.LANGUAGES) + 1 == 8  # English master + seven translations


def test_srt_has_sentence_cues_covering_full_narration():
    srt = delivery.make_srt("First fact. Second question? Last fact!", duration=72)
    assert "00:00:00,000 -->" in srt
    assert "First fact." in srt and "Second question?" in srt and "Last fact!" in srt
    assert "00:01:12,000" in srt


def test_translation_requires_complete_language_results(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test")
    body = {lang: {"title": "Titre", "description": "Desc", "narration": "Narration traduite."}
            for lang in delivery.LANGUAGES}
    response = mock.Mock()
    response.json.return_value = {"choices": [{"message": {"content": json.dumps(body)}}]}
    response.raise_for_status.return_value = None
    with mock.patch.object(delivery.requests, "post", return_value=response):
        translated = delivery.translate_story("Title", "Desc", "Narration.")
    assert set(translated) == set(delivery.LANGUAGES)
    assert translated["ru"]["narration"] == "Narration traduite."


def test_translation_fails_closed_if_any_language_is_missing(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test")
    response = mock.Mock()
    response.json.return_value = {"choices": [{"message": {"content": json.dumps({})}}]}
    response.raise_for_status.return_value = None
    with mock.patch.object(delivery.requests, "post", return_value=response):
        try:
            delivery.translate_story("Title", "Desc", "Narration.")
        except RuntimeError as exc:
            assert "Incomplete translation" in str(exc)
        else:
            raise AssertionError("must reject incomplete translation batch")


def test_localized_seo_captions_and_dub_tracks_are_prepared(tmp_path):
    translated = {code: {"title": "Localized", "description": "Localized desc", "narration": "A true story. Another fact."}
                  for code in delivery.LANGUAGES}
    yt = mock.MagicMock()
    yt.videos.return_value.list.return_value.execute.return_value = {"items": [{
        "snippet": {"title": "English title", "description": "English desc", "categoryId": "27"},
        "localizations": {},
    }]}
    yt.captions.return_value.insert.return_value.execute.return_value = {"id": "caption-id"}
    def synth(text, voice, path):
        Path(path).write_bytes(b"fake voiced dub")
    with mock.patch.object(delivery, "translate_story", return_value=translated), \
         mock.patch.object(delivery, "_synthesize", side_effect=synth):
        result = delivery.prepare_language_assets(
            {"title": "English title", "caption": "English desc", "qa": {"narration": "An English story."}},
            tmp_path, "abc123", yt, media_upload_cls=lambda *a, **k: object())
    assert result["status"] == "prepared"
    assert result["languages"][0] == "en" and len(result["languages"]) == 8
    assert len(result["caption_tracks"]) == 7 and len(result["dub_audio_files"]) == 7
    assert result["dub_tracks_attached"] is False
    assert yt.videos.return_value.update.call_count == 1
    assert yt.captions.return_value.insert.call_count == 7

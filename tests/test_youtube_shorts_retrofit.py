import json
import tempfile
from pathlib import Path
from unittest import mock

from PIL import Image

import youtube_shorts_retrofit as retrofit


def video(vid="n5wUHhtxdVI", visibility="public", indicators=None):
    return {"id": vid, "title": "Starfish Prime #Shorts", "visibility": visibility,
            "short_indicators": ["title_has_shorts"] if indicators is None else indicators,
            "duration_seconds": 73}


def fake_yt():
    yt = mock.MagicMock()
    yt.videos.return_value.list.return_value.execute.return_value = {
        "items": [{"snippet": {"channelId": retrofit.CHANNEL_ID, "thumbnails": {
            "shortsAspectRatio": {"url": "https://example.com/before.jpg"}}}}]}
    return yt


def test_updates_only_selected_public_short_and_backs_up_before_upload():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        photo = root / "source.jpg"
        Image.new("RGB", (640, 900), (50, 60, 70)).save(photo)
        response = mock.Mock(content=b"previous image")
        yt = fake_yt()
        with mock.patch("requests.get", return_value=response), mock.patch.object(
                retrofit, "fetch_archival_photos_for_video", return_value=[str(photo)]):
            rows = retrofit.retrofit(yt, [video(), video("other")], root, root / "report.json", ["n5wUHhtxdVI"])
        assert rows[0]["status"] == "accepted"
        assert (root / "before_n5wUHhtxdVI.jpg").read_bytes() == b"previous image"
        with Image.open(root / "after_n5wUHhtxdVI.jpg") as image:
            assert image.size == (1080, 1920)
        assert yt.thumbnails.return_value.set.call_count == 1
        assert yt.thumbnails.return_value.set.call_args.kwargs["videoId"] == "n5wUHhtxdVI"
        assert json.loads((root / "report.json").read_text())["results"][0]["status"] == "accepted"


def test_never_updates_private_videos_or_if_photo_is_missing():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        yt = fake_yt()
        response = mock.Mock(content=b"before")
        with mock.patch("requests.get", return_value=response), mock.patch.object(
                retrofit, "fetch_archival_photos_for_video", return_value=[]):
            rows = retrofit.retrofit(yt, [video(visibility="unlisted")], root, root / "report.json")
            assert rows[0]["status"] == "failed"
            rows = retrofit.retrofit(yt, [video()], root, root / "report.json")
            assert rows[0]["status"] == "failed"
        yt.thumbnails.return_value.set.assert_not_called()

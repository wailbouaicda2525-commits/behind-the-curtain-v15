"""The hook overlay must never alter the video it is drawn on.

A Short is cut against its narration: one extra frame, one trimmed tail or a
re-encoded audio stream silently desynchronises the whole story. These tests
render a real video and prove the stream is untouched apart from the opening
frames.
"""
import hashlib
import re
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import ffmpeg_text_overlay as overlay

imageio_ffmpeg = pytest.importorskip("imageio_ffmpeg")
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()

HOOK = "Houston, 1970. Oxygen tank explodes 200,000 miles from Earth"


def _video(tmp_path: Path, seconds: int = 4) -> Path:
    path = tmp_path / "source.mp4"
    subprocess.run(
        [FFMPEG, "-y", "-v", "error",
         "-f", "lavfi", "-i", f"testsrc=size=1080x1920:rate=30:duration={seconds}",
         "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}",
         "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-shortest", str(path)], check=True)
    return path


def _frame_count(path: Path) -> int:
    out = subprocess.run([FFMPEG, "-hide_banner", "-i", str(path), "-map", "0:v:0",
                          "-c", "copy", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    return int(re.findall(r"frame=\s*(\d+)", out)[-1])


def _audio_sha(path: Path, tmp_path: Path) -> str:
    raw = tmp_path / f"{path.stem}_audio.bin"
    subprocess.run([FFMPEG, "-y", "-v", "error", "-i", str(path), "-map", "0:a:0",
                    "-c", "copy", "-f", "data", str(raw)], check=True)
    return hashlib.sha256(raw.read_bytes()).hexdigest()


def test_hook_lands_on_the_opening_frames_only(tmp_path):
    source = _video(tmp_path)
    output = tmp_path / "hooked.mp4"
    overlay.burn_hook(source, HOOK, output, ffmpeg=FFMPEG, frames=2)

    def frame_image(path: Path, index: int) -> Image.Image:
        png = tmp_path / f"{path.stem}_{index}.png"
        subprocess.run([FFMPEG, "-y", "-v", "error", "-i", str(path), "-vf",
                        f"select=eq(n\\,{index})", "-vframes", "1", str(png)], check=True)
        return Image.open(png).convert("RGB")

    def plate_change(path: Path, index: int) -> float:
        """Mean absolute pixel difference inside the plate area, 0-255.

        x264 never reproduces an untouched frame bit for bit, so "is the hook
        still there?" cannot be a byte comparison. A drawn plate changes a large
        share of these pixels hard (order 10+); re-encode noise is below 1.
        """
        from PIL import ImageChops, ImageStat
        a = frame_image(output, index).crop((overlay.SAFE_LEFT, 180, overlay.W - overlay.SAFE_RIGHT, 1100))
        b = frame_image(source, index).crop((overlay.SAFE_LEFT, 180, overlay.W - overlay.SAFE_RIGHT, 1100))
        return ImageStat.Stat(ImageChops.difference(a, b)).mean[0]

    assert plate_change(output, 0) > 5, "frame 0 must carry the hook"
    assert plate_change(output, 1) > 5, "frame 1 must carry the hook"
    # From frame 2 on the picture is the story again: only codec noise remains.
    for later in (2, 3, 60):
        assert plate_change(output, later) < 1.0, \
            f"the hook leaked into frame {later} (mean diff {plate_change(output, later):.2f})"


def test_the_video_length_and_audio_survive_byte_for_byte(tmp_path):
    source = _video(tmp_path)
    output = tmp_path / "hooked.mp4"
    overlay.burn_hook(source, HOOK, output, ffmpeg=FFMPEG, frames=2)
    assert _frame_count(output) == _frame_count(source), "an extra/dropped frame desyncs the narration"
    assert _audio_sha(output, tmp_path) == _audio_sha(source, tmp_path), "audio must be copied, not re-encoded"


def test_an_empty_hook_returns_the_original_untouched(tmp_path):
    source = _video(tmp_path, seconds=2)
    report = overlay.burn_hook(source, "   ", tmp_path / "hooked.mp4", ffmpeg=FFMPEG)
    assert report["status"] == "skipped"
    assert not (tmp_path / "hooked.mp4").exists()


def test_text_stays_out_of_the_tiktok_ui():
    """The right rail and the bottom caption block belong to TikTok, not to us."""
    layer = overlay.render_hook_overlay(HOOK)
    left, top, right, bottom = layer.getbbox()
    assert right <= overlay.W - overlay.SAFE_RIGHT, "the hook would sit under the like/share rail"
    assert bottom <= overlay.H - overlay.SAFE_BOTTOM, "the hook would sit under the caption block"
    assert top >= overlay.SAFE_TOP


def test_a_long_hook_is_never_truncated():
    """Shrink to fit; the whole sentence survives, down to the last word."""
    long_hook = ("Soviet submarine commander refused to launch a nuclear torpedo "
                 "while three officers believed war had begun")
    font, lines = overlay.fit_hook(long_hook, 700)
    assert " ".join(lines).replace("  ", " ") == long_hook
    assert lines[-1].strip().endswith("begun"), "the end of the hook must survive"
    assert len(lines) <= 5, "more than five lines cannot be read in a glance"


def test_a_hook_that_cannot_fit_is_refused_not_cropped():
    """A sentence that will not fit must fail here, not reach the viewer halved.

    pulse_hook caps what it hands over (<=78 chars, 11 words), so this is the
    safety net for a caller that ignores that contract.
    """
    too_long = ("Soviet submarine commander refused to launch a nuclear torpedo "
                "while three officers aboard believed the war had already begun")
    with pytest.raises(ValueError):
        overlay.fit_hook(too_long, 700)


def test_the_overlay_stays_a_glance_not_a_paragraph():
    """A hook that needs more than five lines is a hook nobody reads."""
    for hook in ("Houston, 1970. Oxygen tank explodes 200,000 miles from Earth",
                 "Four Japanese carriers burn in five minutes",
                 "In 1962, Soviet submarine commander refused to launch a nuclear torpedo"):
        _, lines = overlay.fit_hook(hook, 700)
        assert len(lines) <= 5, f"{len(lines)} lines for {hook!r}"
        left, top, right, bottom = overlay.render_hook_overlay(hook).getbbox()
        assert bottom <= overlay.H - overlay.SAFE_BOTTOM


def test_a_hook_that_cannot_fit_fails_loudly():
    with pytest.raises(ValueError):
        overlay.fit_hook("word " * 120, 700)

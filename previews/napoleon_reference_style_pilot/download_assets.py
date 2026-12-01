#!/usr/bin/env python3
"""Acquire the verified pilot photographs from Wikimedia Commons.

Original uploads are throttled hard (HTTP 429), and Wikimedia's guidance for
automated clients is to use the standard thumbnail sizes listed in
https://w.wiki/GHai. The renderer's photo plate is 2200 px wide, so a 2560 px
thumbnail is still downscaled — it is not an upscaled web-search image.

Every anchor, credit, licence and context disclosure lives in build_pilot.py
and SOURCES.md. Full-resolution dimensions are recorded from the imageinfo API
so the run log documents exactly what the original is.
"""
from __future__ import annotations

from io import BytesIO
from pathlib import Path
import time

from PIL import Image
import requests

from build_pilot import SOURCES

API = "https://commons.wikimedia.org/w/api.php"
THUMB_WIDTH = 2560
USER_AGENT = (
    "KommunalkaReferencePilot/2.0 "
    "(educational preview-only video; source verification and attribution) "
    "python-requests"
)
PAUSE_SECONDS = 3
BACKOFF_SECONDS = (15, 30, 60)


def commons_file_title(url: str) -> str:
    """Turn a Commons description URL into the File: title used by the API."""
    name = requests.utils.unquote(url.rsplit("/", 1)[-1])
    return name if name.startswith("File:") else "File:" + name


def get_with_backoff(session: requests.Session, url: str, *, params: dict | None = None,
                     timeout: tuple[int, int] = (20, 120), label: str = "") -> requests.Response:
    """Fetch with retries; Wikimedia throttles thumbnails as well as originals."""
    last = None
    for attempt, pause in enumerate((0, *BACKOFF_SECONDS, *BACKOFF_SECONDS), start=1):
        if pause:
            time.sleep(pause)
        try:
            response = session.get(url, params=params, timeout=timeout)
            if response.status_code == 429:
                retry_after = int(response.headers.get("Retry-After") or 0)
                wait = max(retry_after, pause or 10)
                print(f"  throttled {label} (429, attempt {attempt}); waiting {wait}s", flush=True)
                time.sleep(wait)
                continue
            response.raise_for_status()
            return response
        except Exception as exc:  # retried; recorded if every attempt fails
            last = exc
            print(f"  request failed {label} (attempt {attempt}): {exc}", flush=True)
    raise RuntimeError(f"Wikimedia rejected every attempt for {label or url}") from last


def main() -> None:
    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT
    for index, (anchor, source) in enumerate(SOURCES.items(), 1):
        title = commons_file_title(source["url"])
        destination = Path(source["path"])
        destination.parent.mkdir(parents=True, exist_ok=True)
        response = get_with_backoff(
            session,
            API,
            label=title,
            params={
                "action": "query",
                "format": "json",
                "formatversion": "2",
                "prop": "imageinfo",
                "iiprop": "url|size|mime|extmetadata",
                "iiurlwidth": str(THUMB_WIDTH),
                "titles": title,
            },
        )
        pages = response.json()["query"]["pages"]
        page = pages[0]
        if page.get("missing") or "imageinfo" not in page:
            raise RuntimeError(f"No Commons imageinfo for {title}")
        info = page["imageinfo"][0]
        meta = info.get("extmetadata", {})
        licence = meta.get("LicenseShortName", {}).get("value", "unverified")
        artist = meta.get("Artist", {}).get("value", "unverified")
        thumb_url = info.get("thumburl")
        if not thumb_url:
            raise RuntimeError(f"Commons returned no {THUMB_WIDTH}px thumbnail for {title}")

        image_response = get_with_backoff(
            session, thumb_url, timeout=(20, 180), label=f"{anchor} thumbnail"
        )
        content = image_response.content
        with Image.open(BytesIO(content)) as image:
            image.verify()
        with Image.open(BytesIO(content)) as image:
            width, height = image.size
            image_format = image.format
        # Small originals are never upscaled by Commons, so judge against the
        # largest width the source can actually supply, with a plate floor.
        expected_width = min(THUMB_WIDTH, info["width"])
        if width < expected_width * 0.9 or width < 1000:
            raise RuntimeError(
                f"Thumbnail too small: got {width}x{height}, expected about {expected_width}px from a "
                f"{info['width']}x{info['height']} original"
            )
        if width < 2200:
            print(f"  note: {anchor} original is only {width}px wide; plate will be upscaled slightly", flush=True)
        temporary = destination.with_suffix(destination.suffix + ".download")
        temporary.write_bytes(content)
        temporary.replace(destination)
        print(
            f"[{index:02d}/{len(SOURCES)}] {anchor}: plate source {width}x{height} {image_format}, "
            f"{len(content):,} bytes | original {info['width']}x{info['height']} {info['mime']} | "
            f"licence {licence} | artist {requests.utils.unquote(artist)[:90]}",
            flush=True,
        )
        if index < len(SOURCES):
            time.sleep(PAUSE_SECONDS)


if __name__ == "__main__":
    main()

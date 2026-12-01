#!/usr/bin/env python3
"""Acquire the verified original uploads for the single-use pilot photographs.

The sandbox used for editing cannot reliably reach upload.wikimedia.org, while
the preview-only GitHub runner can. Every URL and its context disclosure live
in build_pilot.py / SOURCES.md. No search thumbnail is accepted as an asset.
"""
from __future__ import annotations

from io import BytesIO
from pathlib import Path
import time

from PIL import Image
import requests

from build_pilot import SOURCES


def main() -> None:
    session = requests.Session()
    session.headers["User-Agent"] = "KommunalkaReferencePilot/2.0 (educational preview source acquisition)"
    for index, (anchor, source) in enumerate(SOURCES.items(), 1):
        url = source["original_url"]
        destination = Path(source["path"])
        destination.parent.mkdir(parents=True, exist_ok=True)
        error = None
        for attempt in range(1, 4):
            try:
                response = session.get(url, timeout=(20, 120), allow_redirects=True)
                response.raise_for_status()
                content_type = response.headers.get("Content-Type", "")
                if not content_type.startswith("image/"):
                    raise RuntimeError(f"Expected an image, got {content_type}: {response.url}")
                with Image.open(BytesIO(response.content)) as image:
                    image.verify()
                with Image.open(BytesIO(response.content)) as image:
                    width, height = image.size
                    image_format = image.format
                if min(width, height) < 600:
                    raise RuntimeError(f"Refusing low-resolution source: {width}x{height}")
                temporary = destination.with_suffix(destination.suffix + ".download")
                temporary.write_bytes(response.content)
                temporary.replace(destination)
                print(
                    f"[{index:02d}/{len(SOURCES)}] {anchor}: {width}x{height} "
                    f"{image_format}, {len(response.content):,} bytes <- {response.url}",
                    flush=True,
                )
                break
            except Exception as exc:  # retry transient Wikimedia failures with diagnostics
                error = exc
                print(f"Attempt {attempt}/3 failed for {anchor}: {exc}", flush=True)
                if attempt < 3:
                    time.sleep(attempt * 3)
        else:
            raise RuntimeError(f"Could not acquire original for {anchor}: {url}") from error


if __name__ == "__main__":
    main()

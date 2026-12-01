#!/usr/bin/env python3
"""AI image source for the generated covers (owner, 2026-12-01: "add AI, but keep the method").

The AI image is only the *image* input of the miniature: it goes through exactly the same
pipeline as a sourced archival photo — continuous red treatment (duotone / red wash / halftone),
paper, one hairline frame, the big Cinzel name — so the cover keeps its identity.  The prompt
asks for a period press photograph of the story (no text, no watermark), the result is unique
per story (seeded by topic + title) and is recorded as ``image_source = "ai"`` in the history.

Tiers (same free engines the long-form key art already uses): HuggingFace ZeroGPU FLUX / SD 3.5
-> Google Imagen / Gemini Flash Image (GEMINI_API_KEY) -> AI Horde.  No stock fallback: when
every tier is down the caller simply uses the sourced archival photo.
"""
from __future__ import annotations

import base64
import io
import os
import re
from pathlib import Path
from typing import Any

from PIL import Image

from thumbnail_v40_idea1 import _generate_ai_horde_art, _generate_hf_gradio_flux, _strip_letterbox


def build_prompt(topic: str, title: str = "") -> str:
    """A period press photograph of the story — reads as archival once treated in red."""
    subject = re.sub(r"\s+", " ", f"{topic or ''} {title or ''}").strip(" ?!")[:160] or "a Cold War event"
    return (
        f"Authentic black and white archival press photograph of {subject}. Grainy 20th-century photojournalism, "
        "period clothing, vehicles and architecture, natural available light, slightly faded silver print, "
        "candid documentary framing, one strong central subject, vertical composition. "
        "No text, no letters, no captions, no watermark, no logo, no modern objects."
    )


def _gemini(prompt: str, out_path: Path, aspect: str = "9:16") -> Path | None:
    import requests

    api_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if not api_key:
        return None
    ratio = "9:16" if aspect == "9:16" else "1:1"
    endpoints = [
        (f"https://generativelanguage.googleapis.com/v1beta/models/imagen-3.0-generate-002:predict?key={api_key}",
         {"instances": [{"prompt": prompt}], "parameters": {"sampleCount": 1, "aspectRatio": ratio}}),
        ("https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-image:generateContent?key=" + api_key,
         {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"responseModalities": ["IMAGE"]}}),
    ]
    for url, payload in endpoints:
        try:
            response = requests.post(url, json=payload, timeout=40)
            if response.status_code != 200:
                continue
            body = response.json()
            b64 = None
            if body.get("predictions"):
                b64 = body["predictions"][0].get("bytesBase64Encoded")
            elif body.get("candidates"):
                for part in body["candidates"][0].get("content", {}).get("parts", []):
                    if "inlineData" in part:
                        b64 = part["inlineData"].get("data")
                        break
            if not b64:
                continue
            image = _strip_letterbox(Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGB"))
            out_path.parent.mkdir(parents=True, exist_ok=True)
            image.save(out_path, "JPEG", quality=94)
            return out_path
        except Exception:
            continue
    return None


def generate_cover_image(topic: str, title: str, out_path: Path | str, aspect: str = "9:16") -> dict[str, Any] | None:
    """Generate one period-photo-style image for the story.  None = every engine is down (caller falls back)."""
    out_path = Path(out_path)
    prompt = build_prompt(topic, title)
    tiers = (
        ("huggingface-flux", lambda: _generate_hf_gradio_flux(prompt, aspect=aspect, out_path=out_path, prefer_fast=True)),
        ("gemini", lambda: _gemini(prompt, out_path, aspect=aspect)),
        ("ai-horde", lambda: _generate_ai_horde_art(prompt, aspect, out_path)),
    )
    errors: list[str] = []
    for engine, run in tiers:
        try:
            path = run()
        except Exception as exc:                       # a dead tier must never break the story slot
            errors.append(f"{engine}: {str(exc)[:120]}")
            continue
        if path and Path(path).exists():
            with Image.open(path) as check:
                if min(check.size) < 500:
                    errors.append(f"{engine}: image too small {check.size}")
                    continue
            print(f"[NAPOLEON COVER AI] {engine} -> {path} ({Image.open(path).size})", flush=True)
            return {"path": str(path), "engine": engine, "prompt": prompt, "tier_errors": errors}
        errors.append(f"{engine}: no image")
    print(f"[NAPOLEON COVER AI] every engine is down -> sourced archival photo; {errors}", flush=True)
    return None

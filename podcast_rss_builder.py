#!/usr/bin/env python3
"""
podcast_rss_builder.py — Zero-Cost Automatic Spotify & Apple Podcasts RSS Factory
=================================================================================
Extracts crisp 96kbps MP3 audio from every newly rendered V20.5 Cinema Documentary,
saves it to `docs/podcast/episodes/`, updates `docs/podcast/episodes.json`, and
regenerates:
  - `docs/podcast/feed.xml` (100% Apple Podcasts & Spotify RSS 2.0 + iTunes compliant)
  - `docs/index.html` (clean dark luxury web podcast player)

Served FREE 24/7 via GitHub Pages (`https://<owner>.github.io/<repo>/podcast/feed.xml`).
"""

from __future__ import annotations

import datetime as dt
import email.utils
import html
import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List

BASE_DIR = Path(__file__).resolve().parent
PODCAST_DIR = BASE_DIR / "docs" / "podcast"
EPISODES_DIR = PODCAST_DIR / "episodes"
CATALOG_FILE = PODCAST_DIR / "episodes.json"
FEED_FILE = PODCAST_DIR / "feed.xml"
INDEX_FILE = BASE_DIR / "docs" / "index.html"

OWNER = "wailbouaicda2525-commits"
MAX_EPISODES = 24  # Keeps Git repo lightweight (~200-250 MB max) while preserving 7 weeks of full documentaries


def _channel_meta() -> Dict[str, str]:
    """Auto-detects Behind The Curtain vs History Unsealed cleanly from repo/config."""
    repo_name = (os.environ.get("GITHUB_REPOSITORY", "") + " " + BASE_DIR.name).lower()
    if "history-unsealed" in repo_name or "unsealed" in repo_name:
        return {
            "repo": "history-unsealed-v15",
            "title": "History Unsealed — The Secret Archives Podcast",
            "subtitle": "Forbidden history, lost civilizations, and declassified mysteries narrated in cinema audio.",
            "author": "History Unsealed",
            "email": "historyunsealed.archives@gmail.com",
            "description": (
                "Step into the sealed vaults of world history. Every episode investigates suppressed empires, "
                "forgotten battles, declassified files, and hidden turning points that reshaped civilization. "
                "Produced by History Unsealed (YouTube & Collector's History Books)."
            ),
            "category": "History",
            "yt_url": "https://www.youtube.com/channel/UCsY737TSMuh7KhpfzG3lFgw",
            "accent": "#d4af37",
        }
    return {
        "repo": "behind-the-curtain-v15",
        "title": "Behind The Curtain — Declassified History Podcast",
        "subtitle": "Cold War secrets, intelligence operations, and hidden historical files brought to life.",
        "author": "Behind The Curtain",
        "email": "behindthecurtain.vault@gmail.com",
        "description": (
            "Declassified Cold War files, covert intelligence operations, and the untold human stories hidden "
            "behind official history. New cinema-grade archival audio documentaries every 48 hours. "
            "Produced by Behind The Curtain (YouTube & The Declassified Vault Collector's Editions)."
        ),
        "category": "History",
        "yt_url": "https://www.youtube.com/channel/UCL-K8JsZ68sjxMLB_bPmqGw",
        "accent": "#e11d48",
    }


def _slugify(txt: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "-", (txt or "episode").lower()).strip("-")
    return (s[:48] or "episode").strip("-")


def _fmt_itunes_dur(sec: float) -> str:
    t = max(1, int(round(sec)))
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def _xml_esc(s: str) -> str:
    return (
        (s or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )


def regenerate_rss_and_page(meta: Dict[str, str] | None = None) -> Path:
    meta = meta or _channel_meta()
    PODCAST_DIR.mkdir(parents=True, exist_ok=True)
    EPISODES_DIR.mkdir(parents=True, exist_ok=True)

    base_url = f"https://{OWNER}.github.io/{meta['repo']}"
    feed_url = f"{base_url}/podcast/feed.xml"
    cover_url = f"{base_url}/podcast/cover.jpg"

    eps: List[Dict[str, Any]] = []
    if CATALOG_FILE.exists():
        try:
            eps = json.loads(CATALOG_FILE.read_text(encoding="utf-8"))
        except Exception:
            eps = []

    now_rfc = email.utils.format_datetime(dt.datetime.now(dt.timezone.utc))
    items_xml: List[str] = []
    cards_html: List[str] = []

    for ep in eps:
        mp3_rel = ep["mp3_file"]
        mp3_url = f"{base_url}/podcast/episodes/{mp3_rel}"
        guid = ep.get("guid") or mp3_rel
        title = ep.get("title") or "Untitled Documentary"
        desc = ep.get("description") or title
        pub_rfc = ep.get("pub_rfc2822") or now_rfc
        size_b = int(ep.get("size_bytes") or 0)
        dur_str = ep.get("duration_str") or _fmt_itunes_dur(float(ep.get("duration_sec") or 600))
        yt_link = ep.get("youtube_url") or meta["yt_url"]

        items_xml.append(
            f"""    <item>
      <title>{_xml_esc(title)}</title>
      <description><![CDATA[{desc}]]></description>
      <link>{_xml_esc(yt_link)}</link>
      <guid isPermaLink="false">{_xml_esc(guid)}</guid>
      <pubDate>{_xml_esc(pub_rfc)}</pubDate>
      <enclosure url="{_xml_esc(mp3_url)}" length="{size_b}" type="audio/mpeg"/>
      <itunes:title>{_xml_esc(title)}</itunes:title>
      <itunes:author>{_xml_esc(meta['author'])}</itunes:author>
      <itunes:summary>{_xml_esc(desc[:1500])}</itunes:summary>
      <itunes:duration>{_xml_esc(dur_str)}</itunes:duration>
      <itunes:explicit>false</itunes:explicit>
      <itunes:episodeType>{_xml_esc(ep.get('episode_type', 'full'))}</itunes:episodeType>
    </item>"""
        )

        cards_html.append(
            f"""      <article class="ep">
        <div class="ep-meta">{html.escape(ep.get('date_iso', ''))} · {html.escape(dur_str)}</div>
        <h3>{html.escape(title)}</h3>
        <audio controls preload="none" src="podcast/episodes/{html.escape(mp3_rel)}"></audio>
        <p>{html.escape(desc[:240])}...</p>
        <a class="yt-btn" href="{html.escape(yt_link)}" target="_blank">Watch Full 4K/HD Video on YouTube →</a>
      </article>"""
        )

    rss_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"
     xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd"
     xmlns:atom="http://www.w3.org/2005/Atom"
     xmlns:content="http://purl.org/rss/1.0/modules/content/">
  <channel>
    <title>{_xml_esc(meta['title'])}</title>
    <link>{_xml_esc(base_url)}/</link>
    <atom:link href="{_xml_esc(feed_url)}" rel="self" type="application/rss+xml"/>
    <language>en-us</language>
    <copyright>&#xA9; {dt.datetime.now(dt.timezone.utc).year} {_xml_esc(meta['author'])}</copyright>
    <lastBuildDate>{_xml_esc(now_rfc)}</lastBuildDate>
    <description>{_xml_esc(meta['description'])}</description>
    <itunes:subtitle>{_xml_esc(meta['subtitle'])}</itunes:subtitle>
    <itunes:author>{_xml_esc(meta['author'])}</itunes:author>
    <itunes:summary>{_xml_esc(meta['description'])}</itunes:summary>
    <itunes:type>episodic</itunes:type>
    <itunes:explicit>false</itunes:explicit>
    <itunes:owner>
      <itunes:name>{_xml_esc(meta['author'])}</itunes:name>
      <itunes:email>{_xml_esc(meta['email'])}</itunes:email>
    </itunes:owner>
    <itunes:image href="{_xml_esc(cover_url)}"/>
    <image>
      <url>{_xml_esc(cover_url)}</url>
      <title>{_xml_esc(meta['title'])}</title>
      <link>{_xml_esc(base_url)}/</link>
    </image>
    <itunes:category text="{_xml_esc(meta['category'])}"/>
{chr(10).join(items_xml)}
  </channel>
</rss>
"""
    FEED_FILE.write_text(rss_xml, encoding="utf-8")

    page_html = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>{html.escape(meta['title'])}</title>
  <style>
    body {{ margin:0; font-family:system-ui,-apple-system,sans-serif; background:#090b10; color:#f1f5f9; }}
    .wrap {{ max-width:860px; margin:0 auto; padding:36px 20px 64px; }}
    .hero {{ display:flex; gap:24px; align-items:center; flex-wrap:wrap; border-bottom:1px solid #1e293b; padding-bottom:28px; }}
    .hero img {{ width:170px; height:170px; border-radius:16px; border:2px solid {meta['accent']}; object-fit:cover; }}
    .hero h1 {{ margin:0 0 8px; font-size:28px; }}
    .hero p {{ margin:0 0 14px; color:#94a3b8; line-height:1.5; max-width:560px; }}
    .btn {{ display:inline-block; padding:10px 16px; border-radius:10px; background:{meta['accent']}; color:#fff; text-decoration:none; font-weight:700; margin-right:10px; font-size:14px; }}
    .btn.alt {{ background:#1e293b; color:#e2e8f0; }}
    .ep {{ background:#111622; border:1px solid #1e293b; border-radius:14px; padding:18px 20px; margin-top:18px; }}
    .ep-meta {{ font-size:12px; color:{meta['accent']}; font-weight:700; letter-spacing:.06em; text-transform:uppercase; }}
    .ep h3 {{ margin:6px 0 12px; font-size:19px; }}
    audio {{ width:100%; margin:4px 0 10px; }}
    .ep p {{ color:#94a3b8; font-size:14px; line-height:1.5; margin:0 0 10px; }}
    .yt-btn {{ color:{meta['accent']}; font-size:13px; font-weight:700; text-decoration:none; }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="hero">
      <img src="podcast/cover.jpg" alt="{html.escape(meta['title'])}">
      <div>
        <h1>{html.escape(meta['title'])}</h1>
        <p>{html.escape(meta['description'])}</p>
        <a class="btn" href="podcast/feed.xml">RSS Feed (Spotify &amp; Apple Podcasts)</a>
        <a class="btn alt" href="{html.escape(meta['yt_url'])}" target="_blank">YouTube Channel</a>
      </div>
    </div>
    <section>
{chr(10).join(cards_html)}
    </section>
  </div>
</body>
</html>
"""
    INDEX_FILE.write_text(page_html, encoding="utf-8")
    print(f"[PODCAST RSS OK] {FEED_FILE} ({len(eps)} episodes) | URL: {feed_url}", flush=True)
    return FEED_FILE


def publish_doc_to_podcast_rss(
    mp4_path: str | Path,
    title: str,
    description: str,
    duration_sec: float = 0.0,
    video_id: str = "",
) -> Path:
    """Extracts crisp 96kbps stereo MP3 from documentary MP4 & updates Spotify/Apple RSS feed."""
    meta = _channel_meta()
    PODCAST_DIR.mkdir(parents=True, exist_ok=True)
    EPISODES_DIR.mkdir(parents=True, exist_ok=True)

    date_iso = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    mp3_name = f"{date_iso}_{_slugify(title)}.mp3"
    mp3_out = EPISODES_DIR / mp3_name

    subprocess.run(
        [
            "ffmpeg", "-y", "-i", str(mp4_path),
            "-vn", "-ac", "2", "-ar", "44100", "-b:a", "96k",
            "-id3v2_version", "3",
            "-metadata", f"title={title[:120]}",
            "-metadata", f"artist={meta['author']}",
            "-metadata", f"album={meta['title']}",
            str(mp3_out),
        ],
        check=True,
        capture_output=True,
    )

    eps: List[Dict[str, Any]] = []
    if CATALOG_FILE.exists():
        try:
            eps = json.loads(CATALOG_FILE.read_text(encoding="utf-8"))
        except Exception:
            eps = []

    guid = f"{meta['repo']}-{video_id or mp3_name}"
    eps = [e for e in eps if e.get("guid") != guid]
    yt_url = f"https://www.youtube.com/watch?v={video_id}" if video_id else meta["yt_url"]
    eps.insert(0, {
        "guid": guid,
        "title": title,
        "description": (description or title)[:3000],
        "mp3_file": mp3_name,
        "size_bytes": mp3_out.stat().st_size,
        "duration_sec": round(float(duration_sec or 600), 1),
        "duration_str": _fmt_itunes_dur(float(duration_sec or 600)),
        "date_iso": date_iso,
        "pub_rfc2822": email.utils.format_datetime(dt.datetime.now(dt.timezone.utc)),
        "youtube_url": yt_url,
        "episode_type": "full",
    })

    # Prune oldest MP3s beyond MAX_EPISODES to keep repo size lean
    kept = eps[:MAX_EPISODES]
    kept_names = {e["mp3_file"] for e in kept}
    for old_f in EPISODES_DIR.glob("*.mp3"):
        if old_f.name not in kept_names:
            old_f.unlink(missing_ok=True)

    CATALOG_FILE.write_text(json.dumps(kept, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return regenerate_rss_and_page(meta)

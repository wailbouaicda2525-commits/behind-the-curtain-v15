"""Narration-driven visual direction for V41 NAPOLEON Premium long-form.

Every visual beat follows the actual spoken sentence boundaries (normally 10–15 s),
extracts entities/concepts/dates, and finds sourced Wikimedia Commons stills or
source films when the already-scouted archive does not describe that beat well enough.

The renderer never receives an anonymous list of pictures: it receives a timed
visual plan with queries, layouts, provenance and an honest offline fallback.
"""
from __future__ import annotations

import hashlib
import html
import json
import os
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, Iterable, List, Sequence, Tuple

UA = "BehindTheCurtainV41/NAPOLEON-Premium-Visual-Director"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "been", "before", "after", "but", "by",
    "can", "could", "did", "do", "does", "for", "from", "had", "has", "have", "he", "her",
    "here", "hers", "him", "his", "how", "in", "into", "is", "it", "its", "later", "more",
    "most", "much", "not", "now", "of", "on", "or", "our", "out", "over", "she", "so", "than",
    "that", "the", "their", "them", "then", "there", "these", "they", "this", "those", "through",
    "to", "under", "until", "up", "was", "we", "were", "what", "when", "where", "which", "while",
    "who", "why", "will", "with", "would", "you", "your", "about", "against", "between", "during",
    "within", "without", "across", "among", "became", "become", "began", "begin", "called", "known",
    "chapter", "history", "story", "years", "year", "time", "day", "days", "people", "men", "women",
}
SENTENCE_OPENERS = {
    "After", "Before", "Behind", "But", "By", "During", "For", "From", "He", "Her", "His", "In",
    "Inside", "It", "On", "Once", "Over", "She", "That", "The", "Their", "Then", "There", "These",
    "They", "This", "Those", "Through", "To", "Under", "Until", "When", "Where", "While", "With",
}

# Concepts deliberately describe *visual nouns*, not vague emotional B-roll.
CONCEPTS: Dict[str, Tuple[str, Tuple[str, ...], str]] = {
    "cartography": ("map", ("map", "border", "territory", "river", "coast", "island", "city", "harbor", "harbour", "peninsula", "front line", "frontline", "occupied"), "map"),
    "documents": ("document", ("document", "telegram", "cable", "letter", "report", "newspaper", "treaty", "agreement", "order", "file", "dossier", "transcript", "memorandum", "memo", "diary", "signed", "signature"), "archival document"),
    "comparison": ("split", ("unlike", "versus", "contrary", "meanwhile", "on the other side", "two sides", "both sides", "opposite", "compared"), "comparison"),
    "people": ("portrait", ("president", "premier", "general", "colonel", "admiral", "secretary", "minister", "ambassador", "officer", "agent", "pilot", "scientist", "engineer", "leader", "commander", "mayor", "chancellor"), "portrait"),
    "aviation": ("archive", ("aircraft", "airplane", "plane", "bomber", "fighter", "pilot", "cockpit", "runway", "u-2", "u2", "rocket", "missile", "spacecraft", "launch"), "aircraft"),
    "naval": ("archive", ("submarine", "ship", "ships", "navy", "naval", "fleet", "destroyer", "carrier", "vessel", "torpedo", "ocean", "sea"), "naval vessel"),
    "military": ("archive", ("army", "soldier", "soldiers", "troops", "tank", "tanks", "artillery", "rifle", "battle", "invasion", "surrender", "prisoner", "prisoners", "bunker", "trenches"), "military"),
    "intelligence": ("document", ("cia", "kgb", "intelligence", "espionage", "spy", "spies", "surveillance", "wiretap", "code", "cipher", "secret"), "intelligence archive"),
    "civilian": ("archive", ("civilian", "civilians", "family", "families", "children", "mother", "father", "street", "village", "town", "home", "homes", "kitchen", "school", "food", "chocolate"), "civilian life"),
    "industry": ("archive", ("factory", "factories", "industry", "industrial", "steel", "railway", "railroad", "train", "bridge", "dam", "construction", "workers", "worker", "engine"), "industry"),
}
NUMBER_RE = re.compile(r"(?:\$\s?\d[\d,.]*(?:\s?(?:million|billion|thousand))?|\b\d[\d,.]*\s?(?:%|percent|million|billion|thousand|miles|kilometers|feet|tons|men|women|people|days|hours|minutes|years|ships|aircraft|bombs)\b)", re.I)
YEAR_RE = re.compile(r"\b(?:1[0-9]\d{2}|20[0-2]\d)\b")


def _word_fields(word: Dict[str, Any], speech_off: float) -> Tuple[str, float, float]:
    text = str(word.get("w", word.get("word", ""))).strip()
    start = float(word.get("s", word.get("t0", word.get("start", 0.0)))) + speech_off
    end = float(word.get("e", word.get("t1", word.get("end", start + 0.24)))) + speech_off
    return text, start, max(start + 0.04, end)


def _sentence_spans(words: Sequence[Dict[str, Any]], speech_off: float) -> List[Dict[str, Any]]:
    sentences: List[Dict[str, Any]] = []
    buf: List[Dict[str, Any]] = []
    for raw in words or []:
        text, start, end = _word_fields(raw, speech_off)
        if not text:
            continue
        buf.append({"text": text, "start": start, "end": end})
        hard_stop = bool(re.search(r"[.!?][\"')\]]*$", text))
        soft_stop = bool(re.search(r"[,;:][\"')\]]*$", text)) and len(buf) >= 16
        if hard_stop or soft_stop or len(buf) >= 34:
            sentences.append({
                "start": buf[0]["start"], "end": buf[-1]["end"],
                "text": " ".join(x["text"] for x in buf),
            })
            buf = []
    if buf:
        sentences.append({"start": buf[0]["start"], "end": buf[-1]["end"], "text": " ".join(x["text"] for x in buf)})
    return sentences


def build_narration_beats(
    script: Dict[str, Any], words: Sequence[Dict[str, Any]], voice_dur: float,
    total_dur: float, speech_off: float = 2.0,
) -> List[Dict[str, Any]]:
    """Create sentence-safe 10–15 second beats, never a blind fixed-frame cut.

    A very long spoken sentence may exceed 15 s rather than losing half its visual
    context. Short final beats are folded into the previous beat when reasonable.
    """
    sentences = _sentence_spans(words, speech_off)
    beats: List[Dict[str, Any]] = []
    if sentences:
        i = 0
        cursor = 0.0
        while i < len(sentences):
            j = i
            end = sentences[j]["end"] + 0.10
            while j + 1 < len(sentences):
                candidate = sentences[j + 1]["end"] + 0.10
                elapsed = end - cursor
                if candidate - cursor <= 14.8 or elapsed < 9.0:
                    j += 1
                    end = candidate
                    if end - cursor >= 12.0:
                        break
                else:
                    break
            text = " ".join(s["text"] for s in sentences[i:j + 1]).strip()
            beats.append({"start": cursor, "end": end, "narration_text": text})
            cursor = end
            i = j + 1
        if beats:
            beats[-1]["end"] = max(beats[-1]["end"], float(total_dur))
    else:
        tokens = re.findall(r"\S+", str(script.get("narration") or ""))
        chunks = [" ".join(tokens[i:i + 34]) for i in range(0, len(tokens), 34)] or [str(script.get("chapter_title") or "Archive")]
        step = float(total_dur) / len(chunks)
        beats = [{"start": i * step, "end": (i + 1) * step, "narration_text": text} for i, text in enumerate(chunks)]

    # Avoid a distracting two-second orphan at the end of a chapter.
    if len(beats) >= 2 and beats[-1]["end"] - beats[-1]["start"] < 5.5:
        if beats[-1]["end"] - beats[-2]["start"] <= 20.0:
            beats[-2]["end"] = beats[-1]["end"]
            beats[-2]["narration_text"] = f"{beats[-2]['narration_text']} {beats[-1]['narration_text']}".strip()
            beats.pop()
    for idx, beat in enumerate(beats):
        beat["index"] = idx
        beat["start"] = max(0.0, float(beat["start"]))
        beat["end"] = min(float(total_dur), max(beat["start"] + 0.10, float(beat["end"])))
    return beats


def _tokens(text: str) -> List[str]:
    return [
        tok for tok in re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)?", str(text or "").lower())
        if len(tok) >= 3 and tok not in STOPWORDS
    ]


def _entities(text: str) -> List[str]:
    entities: List[str] = []
    pattern = r"\b[A-Z][A-Za-z0-9'.-]*(?:\s+(?:of|the|de|von|van|[A-Z][A-Za-z0-9'.-]*)){0,3}"
    for match in re.finditer(pattern, str(text or "")):
        value = match.group(0).strip(" .,:;!?-")
        first = value.split()[0]
        if first in SENTENCE_OPENERS and len(value.split()) == 1:
            continue
        if first in SENTENCE_OPENERS and len(value.split()) > 1:
            value = value.split(None, 1)[1]
        value = re.sub(r"\s+(?:of|the)$", "", value).strip()
        if len(value) < 3 or value.lower() in STOPWORDS:
            continue
        if value not in entities:
            entities.append(value)
    return entities[:5]


def analyze_beat(beat: Dict[str, Any], ev: Dict[str, Any], script: Dict[str, Any], seed: int = 0) -> Dict[str, Any]:
    """Attach semantic layout, entities, concepts and precise Commons queries."""
    text = str(beat.get("narration_text") or "")
    low = text.lower()
    tokens = _tokens(text)
    entities = _entities(text)
    years = YEAR_RE.findall(text)
    numbers = NUMBER_RE.findall(text)
    concepts: List[str] = []
    preferred = "archive"
    query_noun = ""
    priorities = {"comparison": 7, "cartography": 6, "documents": 5, "intelligence": 5, "people": 4}
    best_priority = 0
    for name, (layout, triggers, noun) in CONCEPTS.items():
        matched = any(
            (trigger in low) if (" " in trigger or "-" in trigger)
            else bool(re.search(rf"\b{re.escape(trigger)}\b", low))
            for trigger in triggers
        )
        if matched:
            concepts.append(name)
            priority = priorities.get(name, 2)
            if priority > best_priority:
                preferred = layout
                query_noun = noun
                best_priority = priority
    if numbers and len(numbers[0]) <= 30:
        preferred = "data"
    if not query_noun:
        query_noun = entities[0] if entities else (tokens[0] if tokens else str(ev.get("wiki_title") or "history"))

    # Content controls the layout. Seeded variation only breaks monotony between
    # equally valid presentations and prevents the same graphic twice in a row.
    previous = str(beat.get("previous_layout") or "")
    if preferred == previous and preferred not in {"archive", "portrait"}:
        preferred = "editorial" if previous != "editorial" else "archive"
    if preferred == "portrait" and not entities:
        preferred = "editorial"
    if preferred == "split":
        query_noun = entities[0] if entities else query_noun

    topic = str(ev.get("wiki_title") or ev.get("title") or "historical archive")
    year = years[0] if years else str(ev.get("year") or "")
    entity = entities[0] if entities else ""
    queries: List[str] = []

    def add_query(parts: Iterable[str]) -> None:
        value = re.sub(r"\s+", " ", " ".join(str(p).strip() for p in parts if str(p).strip())).strip()
        value = value[:120]
        if value and value.lower() not in {q.lower() for q in queries}:
            queries.append(value)

    if preferred == "map":
        add_query((entity or str(ev.get("location") or ""), topic, year, "map"))
        add_query((topic, "historical map", year))
    elif preferred == "document":
        add_query((entity, topic, query_noun, year))
        add_query((topic, query_noun, year))
    else:
        add_query((entity, topic, query_noun if query_noun != entity else "", year))
        add_query((topic, query_noun, year))
    add_query((entity, year))
    add_query((topic, year))

    beat = dict(beat)
    beat.update({
        "layout": preferred,
        "entities": entities,
        "concepts": concepts,
        "years": years,
        "stat": numbers[0].strip() if numbers else (years[0] if years else ""),
        "keywords": list(dict.fromkeys(tokens))[:12],
        "queries": queries[:4],
        "seed": int(seed),
    })
    return beat


def _strip_html(value: Any) -> str:
    raw = value.get("value") if isinstance(value, dict) else value
    return html.unescape(re.sub(r"<[^>]+>", " ", str(raw or ""))).strip()


def _commons_search(query: str, limit: int = 8, timeout: int = 10) -> List[Dict[str, Any]]:
    params = {
        "action": "query", "format": "json", "generator": "search",
        "gsrsearch": query, "gsrnamespace": "6", "gsrlimit": str(limit),
        "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata", "iiurlwidth": "1600",
    }
    req = urllib.request.Request(COMMONS_API + "?" + urllib.parse.urlencode(params), headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        data = json.loads(response.read().decode("utf-8", errors="ignore"))
    candidates = []
    for page in (data.get("query", {}).get("pages", {}) or {}).values():
        info = (page.get("imageinfo") or [{}])[0]
        mime = str(info.get("mime") or "").lower()
        width, height = int(info.get("width") or 0), int(info.get("height") or 0)
        url = str(info.get("thumburl") or info.get("url") or "")
        if mime not in {"image/jpeg", "image/png"} or not url or width < 600 or height < 360:
            continue
        if min(width, height) <= 0 or max(width / height, height / width) > 3.0:
            continue
        meta = info.get("extmetadata") or {}
        candidates.append({
            "title": str(page.get("title") or ""),
            "url": url,
            "description_url": str(info.get("descriptionurl") or ""),
            "width": width, "height": height,
            "description": _strip_html(meta.get("ImageDescription")),
            "license": _strip_html(meta.get("LicenseShortName")),
            "license_url": _strip_html(meta.get("LicenseUrl")),
            "credit": _strip_html(meta.get("Artist") or meta.get("Credit")),
        })
    candidates.sort(key=lambda row: int(row.get("title") and 1), reverse=True)
    return candidates


def fetch_commons_asset(query: str, out_dir: str, used_urls: set[str] | None = None) -> Dict[str, Any] | None:
    """Download one relevant Commons still and preserve reusable provenance metadata."""
    from io import BytesIO
    from PIL import Image

    used_urls = used_urls or set()
    os.makedirs(out_dir, exist_ok=True)
    try:
        candidates = _commons_search(query)
    except Exception as exc:
        print(f"  [VISUAL DIRECTOR] Commons search skipped for '{query}': {exc}")
        return None
    q_tokens = set(_tokens(query))
    for candidate in candidates:
        if candidate["url"] in used_urls:
            continue
        haystack = f"{candidate['title']} {candidate.get('description', '')}"
        overlap = q_tokens.intersection(_tokens(haystack))
        # Commons' own ranking is useful, but at least one specific term must be
        # visible in the file metadata before we attach it to the narration.
        if q_tokens and not overlap and len(q_tokens) > 2:
            continue
        digest = hashlib.sha1(f"{query}|{candidate['url']}".encode("utf-8")).hexdigest()[:20]
        out_path = os.path.join(out_dir, f"commons_{digest}.jpg")
        meta_path = os.path.join(out_dir, f"commons_{digest}.json")
        if os.path.exists(out_path) and os.path.exists(meta_path):
            try:
                return json.load(open(meta_path, encoding="utf-8"))
            except Exception:
                pass
        try:
            req = urllib.request.Request(candidate["url"], headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=14) as response:
                raw = response.read(18_000_000)
            image = Image.open(BytesIO(raw)).convert("RGB")
            if image.width < 480 or image.height < 340:
                continue
            tmp_path = f"{out_path}.{os.getpid()}.tmp"
            image.save(tmp_path, "JPEG", quality=91, optimize=True)
            os.replace(tmp_path, out_path)
            record = {
                "path": out_path,
                "media_type": "photo",
                "source": "Wikimedia Commons",
                "source_url": candidate["url"],
                "description_url": candidate["description_url"],
                "tag": candidate["title"] + (" — " + candidate["description"][:160] if candidate["description"] else ""),
                "query": query,
                "license": candidate["license"],
                "license_url": candidate["license_url"],
                "credit": candidate["credit"][:240],
                "is_archival": False,
                "exact_story": False,
                "contextual": True,
            }
            tmp_meta = f"{meta_path}.{os.getpid()}.tmp"
            with open(tmp_meta, "w", encoding="utf-8") as handle:
                json.dump(record, handle, indent=2)
            os.replace(tmp_meta, meta_path)
            time.sleep(0.12)
            return record
        except Exception:
            continue
    return None


def _commons_video_search(query: str, limit: int = 6, timeout: int = 10) -> List[Dict[str, Any]]:
    params = {
        "action": "query", "format": "json", "generator": "search",
        "gsrsearch": f"filetype:video {query}", "gsrnamespace": "6", "gsrlimit": str(limit),
        "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata",
    }
    req = urllib.request.Request(COMMONS_API + "?" + urllib.parse.urlencode(params), headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        data = json.loads(response.read().decode("utf-8", errors="ignore"))
    candidates = []
    for page in (data.get("query", {}).get("pages", {}) or {}).values():
        info = (page.get("imageinfo") or [{}])[0]
        mime = str(info.get("mime") or "").lower()
        url = str(info.get("url") or "")
        duration = float(info.get("duration") or 0.0)
        if not (mime.startswith("video/") or mime == "application/ogg") or not url:
            continue
        if duration and duration < 3.0:
            continue
        meta = info.get("extmetadata") or {}
        candidates.append({
            "title": str(page.get("title") or ""), "url": url,
            "description_url": str(info.get("descriptionurl") or ""),
            "description": _strip_html(meta.get("ImageDescription")),
            "license": _strip_html(meta.get("LicenseShortName")),
            "license_url": _strip_html(meta.get("LicenseUrl")),
            "credit": _strip_html(meta.get("Artist") or meta.get("Credit")),
        })
    return candidates


def fetch_commons_video(query: str, out_dir: str, used_urls: set[str] | None = None) -> Dict[str, Any] | None:
    """Fetch a narration-matched source film, normalized to a non-looping 15 s plate."""
    from video_scout_v20 import _transcode_clip

    used_urls = used_urls or set()
    os.makedirs(out_dir, exist_ok=True)
    try:
        candidates = _commons_video_search(query)
    except Exception as exc:
        print(f"  [VISUAL DIRECTOR] Commons film search skipped for '{query}': {exc}")
        return None
    q_tokens = set(_tokens(query))
    for candidate in candidates:
        if candidate["url"] in used_urls:
            continue
        haystack = f"{candidate['title']} {candidate.get('description', '')}"
        if q_tokens and not q_tokens.intersection(_tokens(haystack)) and len(q_tokens) > 2:
            continue
        digest = hashlib.sha1(f"video|{query}|{candidate['url']}".encode("utf-8")).hexdigest()[:20]
        out_path = os.path.join(out_dir, f"commons_film_{digest}.mp4")
        meta_path = os.path.join(out_dir, f"commons_film_{digest}.json")
        if os.path.exists(out_path) and os.path.exists(meta_path):
            try:
                return json.load(open(meta_path, encoding="utf-8"))
            except Exception:
                pass
        # Preserve the original frame geometry; the Premium renderer supplies its
        # own museum wings and never stretches 4:3 archival film into 16:9.
        ok = _transcode_clip(
            candidate["url"], out_path, 1920, 1080, 24,
            start_sec=0.0, dur_sec=15.0, archival_grade=True, is_remote=True,
        )
        if not ok:
            continue
        record = {
            "path": out_path, "media_type": "video", "source": "Wikimedia Commons",
            "source_url": candidate["url"], "description_url": candidate["description_url"],
            "tag": candidate["title"] + (" — " + candidate["description"][:160] if candidate["description"] else ""),
            "query": query, "license": candidate["license"], "license_url": candidate["license_url"],
            "credit": candidate["credit"][:240], "is_archival": False, "exact_story": False,
            "contextual": True, "source_duration_sec": 15.0,
        }
        with open(meta_path, "w", encoding="utf-8") as handle:
            json.dump(record, handle, indent=2)
        return record
    return None


def _existing_media(ev: Dict[str, Any], video_clips: Sequence[Any]) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    by_path: Dict[str, Dict[str, Any]] = {}
    for raw in ev.get("image_records") or []:
        if isinstance(raw, dict) and raw.get("path"):
            by_path[str(raw["path"])] = dict(raw)
    for path in ev.get("images") or []:
        row = by_path.get(str(path), {"path": str(path)})
        row.update({
            "media_type": "photo", "source": row.get("source") or "Verified archival photograph",
            "tag": row.get("tag") or row.get("source_url") or Path(str(path)).stem,
            "is_archival": row.get("is_archival", True), "exact_story": row.get("exact_story", True),
        })
        records.append(row)
    for raw in video_clips or []:
        if isinstance(raw, dict) and raw.get("path"):
            row = dict(raw)
            row["media_type"] = "video"
            records.append(row)
    return records


def _media_score(record: Dict[str, Any], beat: Dict[str, Any]) -> float:
    haystack = " ".join(str(record.get(k) or "") for k in ("tag", "source_url", "description_url", "path", "query"))
    media_tokens = set(_tokens(haystack))
    keys = set(beat.get("keywords") or []) | set(_tokens(" ".join(beat.get("queries") or [])[:2]))
    overlap = len(keys.intersection(media_tokens))
    score = float(overlap * 2.2)
    for entity in beat.get("entities") or []:
        if entity.lower() in haystack.lower():
            score += 5.0
    if record.get("exact_story"):
        score += 0.8
    if record.get("media_type") == "video":
        score += 0.5
    return score


def prepare_visual_beats(
    ev: Dict[str, Any], script: Dict[str, Any], words: Sequence[Dict[str, Any]],
    voice_dur: float, total_dur: float, speech_off: float,
    video_clips: Sequence[Any] | None, work_dir: str,
    allow_network: bool | None = None,
) -> List[Dict[str, Any]]:
    """Build and persist the final timed visual plan used by the renderer."""
    if allow_network is None:
        allow_network = os.environ.get("V41_NAPOLEON_DYNAMIC_MEDIA", "1").lower() not in {"0", "false", "off"}
    os.makedirs(work_dir, exist_ok=True)
    beats = build_narration_beats(script, words, voice_dur, total_dur, speech_off)
    existing = _existing_media(ev, video_clips or [])
    used_urls: set[str] = set()
    used_paths: set[str] = set()
    previous_layout = ""
    plan: List[Dict[str, Any]] = []
    chapter_seed = int(ev.get("chapter_index", 0)) * 1009 + int(ev.get("year", 0) or 0)
    video_target = max(1, int(round(len(beats) * 0.30))) if beats else 0

    for idx, raw_beat in enumerate(beats):
        raw_beat["previous_layout"] = previous_layout
        beat = analyze_beat(raw_beat, ev, script, seed=chapter_seed + idx * 37)
        ranked = sorted(
            existing,
            key=lambda row: _media_score(row, beat) - (3.5 if str(row.get("path")) in used_paths else 0.0),
            reverse=True,
        )
        best_existing = ranked[0] if ranked else None
        best_score = _media_score(best_existing, beat) if best_existing else 0.0
        video_count = sum(1 for row in plan if (row.get("primary") or {}).get("media_type") == "video")
        strong_existing_video = bool(
            best_existing and best_existing.get("media_type") == "video" and best_score >= 5.0
        )
        scheduled_video_target = int(round((idx + 1) * video_target / max(1, len(beats))))
        want_video = beat["layout"] == "archive" and video_count < scheduled_video_target

        dynamic = None
        if allow_network and not strong_existing_video:
            if want_video:
                for query in beat["queries"][:2]:
                    dynamic = fetch_commons_video(query, os.path.join(work_dir, "commons_films"), used_urls)
                    if dynamic:
                        break
            # A failed film search must never leave a blank scene or force an
            # unrelated clip; fall through to the sourced still search.
            if dynamic is None:
                for query in beat["queries"][:2]:
                    dynamic = fetch_commons_asset(query, os.path.join(work_dir, "commons"), used_urls)
                    if dynamic:
                        break
            if dynamic:
                used_urls.add(dynamic["source_url"])
                print(f"  [BEAT {idx + 1:02d} | {beat['start']:06.1f}-{beat['end']:06.1f}s | {beat['layout']} | {dynamic['media_type']}] -> {Path(dynamic['path']).name}")

        prefer_dynamic = bool(dynamic and (
            dynamic.get("media_type") == "video" or beat["layout"] != "archive" or best_score < 5.0
            or (best_existing and best_existing.get("media_type") == "video" and video_count >= video_target)
        ))
        if prefer_dynamic:
            primary = dynamic
        elif best_existing:
            primary = best_existing
        elif dynamic:
            primary = dynamic
        else:
            primary = {"path": "", "media_type": "blank", "source": "Verified archive unavailable", "tag": "No visual source"}

        if beat["layout"] == "map" and not dynamic and ev.get("map_local", {}).get("path"):
            primary = dict(ev["map_local"])
            primary.update({"media_type": "map", "source": "Esri World Imagery", "tag": ev.get("location", "Location study")})
        else:
            primary = dict(primary)
            primary.setdefault("media_type", "photo")
        used_paths.add(str(primary.get("path") or ""))

        secondary = None
        if beat["layout"] == "split":
            secondary = next((
                dict(row) for row in ranked
                if str(row.get("path")) != str(primary.get("path")) and str(row.get("path")) not in used_paths
            ), None)
            if secondary is None:
                secondary = next((dict(row) for row in ranked if str(row.get("path")) != str(primary.get("path"))), None)
            if secondary is None and dynamic:
                secondary = dynamic
            if secondary:
                used_paths.add(str(secondary.get("path") or ""))
        beat["primary"] = primary
        beat["secondary"] = secondary
        beat["previous_layout"] = beat["layout"]
        previous_layout = beat["layout"]
        plan.append(beat)

    manifest = {
        "system": "V41 NAPOLEON PREMIUM",
        "chapter": script.get("chapter_title"),
        "timing_policy": "sentence-aware visual beats; normally 10–15 seconds",
        "source_film_target_ratio": 0.30,
        "source_film_target_beats": video_target,
        "source_film_actual_beats": sum(1 for row in plan if (row.get("primary") or {}).get("media_type") == "video"),
        "dynamic_media": bool(allow_network),
        "beats": plan,
    }
    with open(os.path.join(work_dir, "visual_plan.json"), "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, indent=2, ensure_ascii=False)
    return plan

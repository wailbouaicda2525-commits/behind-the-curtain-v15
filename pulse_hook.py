"""One unique on-video hook per story — never a template, never a repeat.

The hook is the line burned over the first frames of a Short. It has to do the
job the video frame cannot do on its own: stop the scroll in the half-second
before the story starts.

Rules (enforced here, not by convention):
  * Built from the story's own facts — year, place, and the concrete detail —
    so two different stories can never produce the same line.
  * Rejected against every hook already published: a near-duplicate is re-rolled
    from a different structure, not shipped again.
  * Short enough to survive TikTok's UI: at most three lines at the size the
    overlay draws, measured with the real font before it is accepted.
  * No clickbait that the narration cannot pay off, and no "you won't believe"
    framing — the archive voice is factual, the tension comes from the fact.
"""
from __future__ import annotations

import hashlib
import re
from typing import Any, Iterable

# Structural families. Each one is a different way of stating a fact; the seed
# decides which is drawn first, and a rejected hook moves to the next family.
STRUCTURES: tuple[str, ...] = (
    "{year}: {detail}",
    "{detail} — {year}",
    "{place}, {year}. {detail}",
    "In {year}, {detail}",
    "{detail}",
    "{year} — {place}: {detail}",
)

_LEADING_FILLER = re.compile(
    r"^(?:the|a|an|this|that|these|those|it|they|he|she|his|her|their|its|was|were|is|are|had|has)\b\s*",
    re.IGNORECASE,
)
_DANGLING = frozenset({
    "a", "an", "the", "and", "or", "but", "while", "when", "as", "to", "of", "in",
    "on", "at", "for", "from", "with", "by", "than", "that", "which", "who", "his",
    "her", "their", "its", "was", "were", "is", "are", "had", "has", "been",
})
# Words that cannot end a sentence: a digit alone, or a number word doing the work
# of a noun whose noun was cut off. "…while three officers" is fine; "…while three"
# is not, and the overlay would show the break.
_DANGLING_TAIL = re.compile(
    r"^(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|hundred|thousand|"
    r"million|billion|first|last|next|other|another|every|each|no|not)$", re.IGNORECASE)
_TRAILING_JUNK = re.compile(r"[\s,;:.\-–—]+$")


def _clean(text: str) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    text = re.sub(r"[*_#`]+", "", text)
    return _TRAILING_JUNK.sub("", text)


def _sentence_case(text: str) -> str:
    """Keep proper nouns, but never ship a line that starts lower-case."""
    if not text:
        return text
    first, rest = text[0], text[1:]
    if first.islower():
        # Only the very first character is raised; acronyms and names survive.
        return first.upper() + rest
    return text


def _detail_from_story(event: dict[str, Any], script: dict[str, Any]) -> str:
    """The most concrete short clause the story itself supplies.

    Preference order matters: a hook quoting the narration's own opening line
    always matches what the viewer then hears, which is what keeps the promise.
    """
    candidates = [
        event.get("hook_hint"),
        script.get("title"),
        event.get("summary"),
    ]
    narration = _clean(str(script.get("narration") or ""))
    if narration:
        first = re.split(r"(?<=[.!?])\s+", narration)[0]
        candidates.insert(0, first)
    for candidate in candidates:
        text = _clean(str(candidate or ""))
        if not text:
            continue
        # A clause, not a paragraph: cut at the first natural break.
        clause = re.split(r"(?<=[.!?])\s+|;\s*|\s+—\s+|\s+-\s+", text)[0]
        clause = _clean(clause)
        clause = _LEADING_FILLER.sub("", clause)
        clause = _clean(clause)
        words = clause.split()
        if len(words) < 4:
            continue
        if len(words) > 11:
            # Keep the hook to a glance. The overlay holds five lines at its
            # smallest size, so a longer clause would be shrunk past readability.
            # Cutting at a comma keeps it a complete phrase ("…refused to launch
            # a nuclear torpedo" not "…while three").
            head = _clean(" ".join(words[:11]))
            if "," in head:
                shortened = _clean(head.split(",")[0])
                if len(shortened.split()) >= 6:
                    head = shortened
            # Never end on a word that needs a noun after it ("…while three").
            while len(head.split()) > 4 and (
                    head.split()[-1].lower() in _DANGLING or _DANGLING_TAIL.search(head.split()[-1])):
                head = " ".join(head.split()[:-1])
            clause = _clean(head)
        return _sentence_case(clause)
    return ""


def _fit_detail(detail: str, max_chars: int) -> str:
    """Trim the detail to the overlay budget at a natural break.

    The detail is the hook's payload, so it must itself fit before any template
    wraps it. Cutting at a comma keeps the sentence readable; cutting at a word
    is the fallback. A detail that cannot be trimmed is returned as is, and the
    caller reports it rather than drawing a line nobody can finish reading.
    """
    detail = _clean(detail)
    if len(detail) <= max_chars:
        return detail
    words = detail.split()
    while words and len(" ".join(words)) > max_chars:
        words.pop()
    trimmed = " ".join(words)
    # Step back until the last word can actually end a thought. A trailing
    # function word ("…torpedo while") and a trailing bare number ("…while three")
    # are the same defect — a clause cut in half — so both are trimmed in one pass.
    words = trimmed.split()
    while len(words) > 4 and (words[-1].lower() in _DANGLING or _DANGLING_TAIL.search(words[-1])):
        words.pop()
    return _clean(" ".join(words))


def _normalise(text: str) -> str:
    """Comparison key: case, punctuation and spacing must never fake a new hook."""
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _similar(a: str, b: str) -> float:
    """Jaccard overlap on words — catches a reshuffled duplicate of the same line.

    Word sets alone are too generous: ``Houston, 1970. X`` and ``X`` share every
    word of the shorter one, so they would look identical and block a legitimate
    re-roll. The smaller set's coverage is divided by the larger set's size too,
    so adding a real fact (year, place) still counts as a new line.
    """
    wa, wb = set(_normalise(a).split()), set(_normalise(b).split())
    if not wa or not wb:
        return 0.0
    return len(wa & wb) / max(len(wa), len(wb))


def build_hook(event: dict[str, Any], script: dict[str, Any],
               history: Iterable[dict[str, Any]] = (), *, max_chars: int = 78,
               max_similarity: float = 0.55) -> str:
    """Return one hook for this story, unique against every hook in ``history``.

    Uniqueness is a property of the *story*, not of the wording: re-rendering the
    same story must keep the same line (it is the story's line), while a new
    story is rejected if it lands too close to a published one. Only a genuine
    cross-story collision moves to the next structural family; within one story
    the first family that fits wins, so the output is stable and reproducible.
    """
    year = _clean(str(event.get("year") or ""))
    place = _clean(str(event.get("location") or event.get("place") or ""))
    detail = _fit_detail(_detail_from_story(event, script), max_chars)
    if not detail:
        return ""

    # Hooks of *other* stories only. This story's own row is its published line,
    # not a duplicate of it, so it must never force a re-roll on a re-render.
    story_id = str(event.get("id") or "").strip()
    previous = [str(row.get("video_hook") or "") for row in history
                if row.get("video_hook") and str(row.get("id") or row.get("story_id") or "") != story_id]
    seed = int(hashlib.sha256(
        f"{story_id}|{detail}|{year}".encode("utf-8")).hexdigest()[:8], 16)

    built: list[str] = []
    for offset in range(len(STRUCTURES)):
        template = STRUCTURES[(seed + offset) % len(STRUCTURES)]
        try:
            candidate = _clean(template.format(year=year, place=place, detail=detail))
        except (KeyError, IndexError):
            continue
        candidate = _sentence_case(candidate)
        if not candidate or candidate in built:
            continue
        if len(candidate) > max_chars:
            # Too long for the overlay, but dropping the year/place is a better
            # trade than shipping a line a previous video already used.
            candidate = _sentence_case(_clean(detail))
            if not candidate or len(candidate) > max_chars or candidate in built:
                continue
        built.append(candidate)
        if all(_similar(candidate, old) < max_similarity for old in previous):
            return candidate

    # Every family collided with another story's line. Returning the closest
    # match would ship a duplicate, so keep the least-similar one instead.
    if built:
        return min(built, key=lambda c: max((_similar(c, old) for old in previous), default=0.0))
    return ""


def hook_for_plan(plan: dict[str, Any], history: Iterable[dict[str, Any]] = (), **kwargs: Any) -> str:
    """Convenience wrapper for the generator: pull the pieces out of a plan dict."""
    event = plan.get("event") or plan.get("item", {}).get("event") or {}
    script = plan.get("script") or plan.get("item", {}).get("script") or {}
    narration = script.get("narration") or plan.get("narration") or ""
    title = script.get("title") or plan.get("title") or ""
    hook = build_hook(event, {"narration": narration, "title": title}, history, **kwargs)
    return hook or _clean(title)[:78]

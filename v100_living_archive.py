"""V100 Living Archive production policy shared by all flagship long-form channels.

Hard rules:
- Authentic moving archive / satellite / primary documents before generated imagery.
- Every episode receives a different narrative grammar; no six-act visual template repetition.
- AI reconstruction is last resort and must be labeled DRAMATIC RECONSTRUCTION.
- A source ledger is emitted for every episode.
- A temporary release gate guarantees the approved rollout cannot publish before 2026-11-30 UTC.
"""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

DEFAULT_RELEASE_NOT_BEFORE_UTC = "2026-11-30T00:00:00Z"

_ARCHITECTURES = {
    "behind_the_curtain": [
        {
            "id": "forensic_cold_case",
            "name": "Forensic Cold Case",
            "opening": "Open on one unexplained primary-source detail; reconstruct the case by connecting documents, people and places.",
            "middle": "Each chapter must answer one question and expose a harder contradiction. Use an evidence graph, not a generic chronology.",
            "climax": "Return to the opening detail and prove why its original interpretation was incomplete.",
        },
        {
            "id": "countdown_operation",
            "name": "Countdown Operation",
            "opening": "Begin at the last safe minute before the operation could fail, then rewind to the first irreversible decision.",
            "middle": "Advance against a visible clock; alternate command decisions, field consequences and verified logistics.",
            "climax": "Let the clock reach zero before revealing the operational consequence.",
        },
        {
            "id": "false_memory",
            "name": "False Memory Investigation",
            "opening": "Present the famous public version, then isolate the one archival fact that does not fit.",
            "middle": "Test the myth against dated film, documents and mutually independent sources.",
            "climax": "Replace the familiar story with the source-supported version without sensational fabrication.",
        },
        {
            "id": "ghost_frame",
            "name": "Ghost Frame",
            "opening": "Freeze an authentic archival frame on a tiny number, object, face or gesture that opens the entire case.",
            "middle": "Trace that detail through records, maps and witness accounts; revisit the frame with new meaning.",
            "climax": "Reveal what the audience could not have noticed in the opening frame.",
        },
        {
            "id": "inside_the_room",
            "name": "Inside the Room",
            "opening": "Enter one documented room at the precise time a hidden decision was made.",
            "middle": "Stay close to the participants, using documents and spatial reconstruction to explain what each person knew.",
            "climax": "Expose the sentence, order or silence that changed the outcome.",
        },
        {
            "id": "object_biography",
            "name": "Biography of an Object",
            "opening": "Begin with one real object: a tape, key, aircraft, camera, briefcase or coded page.",
            "middle": "Follow the object across owners, borders and records; the object is the spine, not decorative B-roll.",
            "climax": "Show how the object's final location resolves the hidden operation.",
        },
        {
            "id": "parallel_witnesses",
            "name": "Parallel Witnesses",
            "opening": "Start the same minute from two documented viewpoints that do not yet know they are connected.",
            "middle": "Intercut their timelines while maps and records expose what neither witness could see.",
            "climax": "Synchronize both viewpoints at the decisive event.",
        },
        {
            "id": "archive_chain_reaction",
            "name": "Archive Chain Reaction",
            "opening": "Open a primary document whose final line points to another file.",
            "middle": "Each source unlocks the next—film to ledger, ledger to map, map to testimony—without repeating a fixed dossier layout.",
            "climax": "The last source changes the meaning of the first.",
        },
    ],
    "history_unsealed": [
        {
            "id": "one_human_day",
            "name": "One Human Day",
            "opening": "Anchor the first minute to one documented person and one ordinary task under extraordinary conditions.",
            "middle": "Expand from the human scale to systems, policy and geography, then return regularly to the person.",
            "climax": "Resolve the large event through the consequence visible in that person's life.",
        },
        {
            "id": "city_as_character",
            "name": "City as Character",
            "opening": "Enter one street at a precise hour using authentic images, maps and ambient reconstruction.",
            "middle": "Let transport, food, weather, housing and rumor reveal the city as a living system.",
            "climax": "Show the same street after the turning point.",
        },
        {
            "id": "before_after",
            "name": "Before / After",
            "opening": "Match the same real place or object before and after the event.",
            "middle": "Explain every visible change through evidence and people, not a generic timeline.",
            "climax": "Return to the matched frame and reveal the least obvious transformation.",
        },
        {
            "id": "recovered_voice",
            "name": "Recovered Voice",
            "opening": "Begin with a sourced diary, letter, broadcast or testimony; the voice carries the first question.",
            "middle": "Set the testimony against film, statistics and independent records; distinguish memory from verification.",
            "climax": "Reveal what later archives confirm—or correct—about the voice.",
        },
        {
            "id": "disaster_clock",
            "name": "Disaster Clock",
            "opening": "Start immediately before the first irreversible failure with the exact documented time.",
            "middle": "Move minute by minute only where sources support the clock; widen to causes between critical beats.",
            "climax": "Let the final minute play with restrained narration and authentic sound.",
        },
        {
            "id": "ordinary_object",
            "name": "Ordinary Object, Extraordinary History",
            "opening": "Open on a ration card, ticket, meal, tool, photograph or household object.",
            "middle": "Use the object's price, scarcity and movement to explain the wider historical system.",
            "climax": "Show what the object meant after the crisis ended.",
        },
        {
            "id": "myth_vs_record",
            "name": "Myth versus Record",
            "opening": "State the familiar claim, then display the dated source that complicates it.",
            "middle": "Test competing interpretations fairly against primary evidence.",
            "climax": "Deliver a precise verdict and preserve any genuine uncertainty.",
        },
        {
            "id": "three_lives",
            "name": "Three Lives, One Event",
            "opening": "Introduce three real people separated by role, class or location on the same day.",
            "middle": "Intercut their documented choices without forcing them into an artificial meeting.",
            "climax": "Show how the same event produced three different afterlives.",
        },
    ],
    "last_map_standing": [
        {
            "id": "geographic_chain_reaction",
            "name": "Geographic Chain Reaction",
            "opening": "Start at the first failure point, then follow the physical chain across real infrastructure and terrain.",
            "middle": "Move system by system—energy, water, food, transport—rather than repeating elimination rounds.",
            "climax": "Reveal why the winner survives because of one geographic relationship, not a scoreboard alone.",
        },
        {
            "id": "data_detective",
            "name": "Data Detective",
            "opening": "Expose one counterintuitive outlier in the public data before showing the simulation.",
            "middle": "Interrogate each metric, uncertainty and tradeoff; let the map answer a question, not perform decoration.",
            "climax": "Return to the outlier and show whether the full model confirms or overturns it.",
        },
        {
            "id": "logistics_xray",
            "name": "Logistics X-Ray",
            "opening": "Enter the supply network behind one everyday necessity.",
            "middle": "Strip the system into ports, roads, storage, power and human demand using real geospatial data.",
            "climax": "Show the single bottleneck that decides the final map.",
        },
        {
            "id": "two_maps_one_world",
            "name": "Two Maps, One World",
            "opening": "Place two legitimate maps side by side that appear to predict opposite outcomes.",
            "middle": "Reconcile them by changing scale and exposing hidden variables.",
            "climax": "Merge both maps into the final model and explain the reversal.",
        },
        {
            "id": "border_timeline",
            "name": "Border Timeline",
            "opening": "Begin with one border or corridor at the moment it becomes decisive.",
            "middle": "Animate change through time with dated satellite, historical map and infrastructure evidence.",
            "climax": "Freeze the border at the exact configuration that determines the outcome.",
        },
        {
            "id": "human_scale_simulation",
            "name": "Human-Scale Simulation",
            "opening": "Translate the model into one household, town or worker before zooming to the continent.",
            "middle": "Alternate human consequences with real data and map mechanics.",
            "climax": "Return from the global map to the original human unit and quantify the result.",
        },
        {
            "id": "reverse_model",
            "name": "Reverse Model",
            "opening": "Reveal the last survivor but hide the decisive variable.",
            "middle": "Work backward through eliminations as a forensic audit of the model.",
            "climax": "Expose the variable only after all plausible alternatives fail.",
        },
        {
            "id": "uncertainty_lab",
            "name": "Uncertainty Laboratory",
            "opening": "Show how one small assumption changes the map dramatically.",
            "middle": "Run three evidence-based branches with visible assumptions and no false certainty.",
            "climax": "Identify which outcome is robust across all three branches.",
        },
    ],
}

ASSET_POLICY = {
    "authentic_archive_and_primary_sources_target_pct": 65,
    "maps_data_and_documents_target_pct": 25,
    "labeled_reconstruction_max_pct": 10,
    "stock_atmosphere_max_pct": 10,
    "unlabeled_ai_archive_allowed": False,
    "wrong_event_lookalike_allowed": False,
    "repeat_visual_template_allowed": False,
}


def _parse_utc(value: str) -> datetime:
    value = value.strip().replace("Z", "+00:00")
    dt = datetime.fromisoformat(value)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def release_gate_allows(*, dry_run: bool = False, now_utc: datetime | None = None) -> bool:
    """Block every non-dry production/upload before the user's approved tomorrow gate."""
    if dry_run:
        print("[V100 RELEASE GATE] Dry-run allowed; uploading remains disabled by caller.")
        return True
    gate = _parse_utc(os.environ.get("V100_RELEASE_NOT_BEFORE_UTC", DEFAULT_RELEASE_NOT_BEFORE_UTC))
    now = now_utc or datetime.now(timezone.utc)
    if now < gate:
        print(f"[V100 RELEASE GATE] HOLD — no video may launch before {gate.isoformat()} (now={now.isoformat()}).")
        return False
    return True


def assert_upload_allowed(now_utc: datetime | None = None) -> None:
    """Final fail-closed guard placed directly inside every YouTube uploader."""
    if os.environ.get("V100_ALLOW_EARLY_UPLOAD", "0").strip().lower() in {"1", "true", "yes"}:
        return
    if not release_gate_allows(dry_run=False, now_utc=now_utc):
        raise RuntimeError("V100 release gate blocked an early upload. Wait for the approved scheduled day.")


def _load_history(path: Path) -> list[dict[str, Any]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def build_episode_plan(topic: str, year: Any, channel_key: str, work_dir: str | os.PathLike[str], history_path: str | os.PathLike[str] = "state/v100_narrative_history.json") -> dict[str, Any]:
    """Select a fresh narrative grammar, avoiding the last five structures on this channel."""
    pool = _ARCHITECTURES.get(channel_key, _ARCHITECTURES["behind_the_curtain"])
    hp = Path(history_path)
    history = _load_history(hp)
    recent = {x.get("architecture_id") for x in history[-5:]}
    eligible = [x for x in pool if x["id"] not in recent] or pool
    seed = int(hashlib.sha256(f"{channel_key}|{topic}|{year}".encode("utf-8")).hexdigest()[:16], 16)
    chosen = eligible[seed % len(eligible)]
    plan = {
        "version": "V100-LIVING-ARCHIVE",
        "topic": topic,
        "year": year,
        "channel_key": channel_key,
        "architecture_id": chosen["id"],
        "architecture_name": chosen["name"],
        "opening_direction": chosen["opening"],
        "middle_direction": chosen["middle"],
        "climax_direction": chosen["climax"],
        "asset_policy": dict(ASSET_POLICY),
        "source_rules": [
            "Use authentic event footage first; never substitute unrelated vintage film.",
            "Preserve original aspect ratio inside a cinematic field instead of stretching 4:3 footage.",
            "Every moving archive clip and primary document must retain source identity in the ledger.",
            "If no real footage exists, use verified stills/documents/maps before reconstruction.",
            "Every generated reconstruction must carry an on-screen DRAMATIC RECONSTRUCTION label.",
        ],
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    wd = Path(work_dir); wd.mkdir(parents=True, exist_ok=True)
    (wd / "v100_episode_plan.json").write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding="utf-8")
    hp.parent.mkdir(parents=True, exist_ok=True)
    history.append({k: plan[k] for k in ("topic", "year", "architecture_id", "architecture_name", "created_at_utc")})
    hp.write_text(json.dumps(history[-120:], indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[V100 NARRATIVE] {chosen['name']} selected; last-five repetition guard active.")
    return plan


def script_directive(plan: dict[str, Any]) -> str:
    return (
        "V100 UNIQUE NARRATIVE GRAMMAR — THIS IS NOT A REUSABLE SIX-ACT TEMPLATE:\n"
        f"Architecture: {plan['architecture_name']}\n"
        f"Opening: {plan['opening_direction']}\n"
        f"Middle: {plan['middle_direction']}\n"
        f"Climax: {plan['climax_direction']}\n"
        "Write the story around available primary evidence. Do not force dossier, map, countdown, witness, or HUD devices into every chapter. "
        "Every chapter must introduce a new source, human consequence, spatial relationship, or verified contradiction. "
        "Never invent quotations, radio dialogue, diary lines, dates, statistics, or archival provenance.\n"
    )


def write_source_ledger(clips: Iterable[dict[str, Any]], out_path: str | os.PathLike[str], plan: dict[str, Any] | None = None) -> dict[str, Any]:
    rows = []
    for idx, clip in enumerate(clips):
        rows.append({
            "index": idx,
            "path": str(clip.get("path", "")),
            "source": clip.get("source", "unknown"),
            "source_url": clip.get("source_url", ""),
            "source_start_sec": clip.get("source_start_sec"),
            "source_duration_sec": clip.get("source_duration_sec"),
            "source_id_or_tag": clip.get("tag", ""),
            "authentic_archive": bool(clip.get("is_archival")),
            "exact_story": bool(clip.get("exact_story")),
            "editor_score": clip.get("editor_score"),
            "reconstruction": bool(clip.get("reconstruction", False)),
        })
    archival = sum(1 for x in rows if x["authentic_archive"] and x["exact_story"])
    report = {
        "version": "V100-LIVING-ARCHIVE",
        "episode_plan": plan or {},
        "clip_count": len(rows),
        "exact_archival_clip_count": archival,
        "exact_archival_clip_share": round(archival / max(1, len(rows)), 4),
        "clips": rows,
    }
    p = Path(out_path); p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[V100 SOURCE LEDGER] {archival}/{len(rows)} moving clips are exact-story archive; ledger={p}")
    return report

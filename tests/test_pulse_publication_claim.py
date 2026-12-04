import datetime as dt
import json
import sys
from pathlib import Path

import pytest

from pulse_publication_claim import claim_slot, finalize_claim, merge_claims


def make_plan(path, event_id="btc:area_51", title="Area 51"):
    path.write_text(json.dumps({"item": {"title": title, "history_entry": {"id": event_id}}}), encoding="utf-8")
    return path


def make_receipt(path, slot="pulse-20261202-1343", event_id="btc:area_51",
                 platforms=None, tiktok="sent", facebook="published", youtube="published"):
    path.write_text(json.dumps({
        "social_slot": slot,
        "event_id": event_id,
        "tiktok_channel": "primary",
        "platforms": platforms or ["tiktok", "facebook_reels", "youtube_shorts"],
        "tiktok_status": tiktok,
        "buffer_post_id": "buffer-1",
        "facebook_status": facebook,
        "facebook_reel_id": "fb-1",
        "youtube_status": youtube,
        "youtube_short": {"youtube_video_id": "yt-1"},
    }), encoding="utf-8")
    return path


def test_claim_is_created_with_stable_story_and_slot(tmp_path):
    plan = make_plan(tmp_path / "plan.json")
    state = tmp_path / "claims.json"
    row = claim_slot("pulse-20261202-1343", plan, "run-1", state_path=state)
    assert row["status"] == "claimed"
    assert row["event_id"] == "btc:area_51"
    stored = json.loads(state.read_text())
    assert stored["claims"] == [row]


def test_duplicate_slot_is_fail_closed(tmp_path):
    plan = make_plan(tmp_path / "plan.json")
    state = tmp_path / "claims.json"
    claim_slot("pulse-20261202-1343", plan, "run-1", state_path=state)
    with pytest.raises(RuntimeError, match="Duplicate publish blocked"):
        claim_slot("pulse-20261202-1343", plan, "run-2", state_path=state)


def test_same_story_cannot_be_reclaimed_under_a_different_slot(tmp_path):
    plan = make_plan(tmp_path / "plan.json")
    state = tmp_path / "claims.json"
    claim_slot("pulse-20261202-1343", plan, "run-1", state_path=state)
    with pytest.raises(RuntimeError, match="Duplicate publish blocked"):
        claim_slot("pulse-now-20261202-1400", plan, "run-2", state_path=state)


def test_matching_success_receipt_completes_claim_and_records_all_platform_ids(tmp_path):
    plan = make_plan(tmp_path / "plan.json")
    state = tmp_path / "claims.json"
    slot = "pulse-20261202-1343"
    claim_slot(slot, plan, "run-1", state_path=state)
    receipt = make_receipt(tmp_path / "receipt.json", slot=slot)
    result = finalize_claim(slot, receipt, state)
    assert result["status"] == "completed"
    row = json.loads(state.read_text())["claims"][0]
    assert row["platform_post_ids"] == {
        "tiktok": "buffer-1", "facebook_reels": "fb-1", "youtube_shorts": "yt-1"
    }


def test_malformed_receipt_does_not_throw_or_release_claim(tmp_path):
    plan = make_plan(tmp_path / "plan.json")
    state = tmp_path / "claims.json"
    slot = "pulse-20261202-1343"
    claim_slot(slot, plan, "run-1", state_path=state)
    receipt = tmp_path / "receipt.json"
    receipt.write_text("{not-json", encoding="utf-8")
    result = finalize_claim(slot, receipt, state)
    assert result["updated"] is False
    assert "unreadable" in result["reason"]
    assert json.loads(state.read_text())["claims"][0]["status"] == "claimed"


def test_missing_or_mismatched_receipt_leaves_claim_locked(tmp_path):
    plan = make_plan(tmp_path / "plan.json")
    state = tmp_path / "claims.json"
    slot = "pulse-20261202-1343"
    claim_slot(slot, plan, "run-1", state_path=state)
    receipt = make_receipt(tmp_path / "receipt.json", slot="pulse-other")
    result = finalize_claim(slot, receipt, state)
    assert result["updated"] is False
    assert json.loads(state.read_text())["claims"][0]["status"] == "claimed"


def test_partial_receipt_remains_ambiguous_and_blocks_retry(tmp_path):
    plan = make_plan(tmp_path / "plan.json")
    state = tmp_path / "claims.json"
    slot = "pulse-20261202-1343"
    claim_slot(slot, plan, "run-1", state_path=state)
    receipt = make_receipt(tmp_path / "receipt.json", slot=slot, youtube="failed")
    result = finalize_claim(slot, receipt, state)
    assert result["status"] == "ambiguous"
    with pytest.raises(RuntimeError, match="Duplicate publish blocked"):
        claim_slot(slot, plan, "run-2", state_path=state)


def test_released_no_upload_claim_is_audited_but_not_a_blocking_lock(tmp_path):
    plan = make_plan(tmp_path / "plan.json", event_id="btc:castle_bravo")
    state = tmp_path / "claims.json"
    state.write_text(json.dumps({"version": 1, "claims": [{
        "slot": "pulse-old", "event_id": "btc:castle_bravo", "status": "released_no_upload",
        "resolution_note": "Publisher step was skipped; no upload request was made.",
    }]}), encoding="utf-8")
    new_claim = claim_slot("pulse-new", plan, "run-2", state_path=state)
    assert new_claim["status"] == "claimed"
    rows = json.loads(state.read_text())["claims"]
    assert rows[0]["status"] == "released_no_upload"
    assert rows[1]["status"] == "claimed"


def test_export_exclusions_includes_claimed_story_ids(tmp_path, monkeypatch, capsys):
    plan = make_plan(tmp_path / "plan.json", event_id="btc:berlin_wall")
    state = tmp_path / "claims.json"
    claim_slot("pulse-old", plan, "run-1", state_path=state)
    output = tmp_path / "exclude.json"
    monkeypatch.setattr(sys, "argv", [
        "pulse_publication_claim.py", "export-exclusions", "--state", str(state),
        "--output", str(output),
    ])
    from pulse_publication_claim import main
    main()
    assert json.loads(output.read_text()) == [{"id": "btc:berlin_wall"}]
    assert '"excluded_story_count": 1' in capsys.readouterr().out


def test_duplicate_claim_cli_is_a_successful_noop_and_keeps_the_lock(tmp_path, monkeypatch, capsys):
    plan = make_plan(tmp_path / "plan.json")
    state = tmp_path / "claims.json"
    slot = "pulse-peak-lunch-20261202"
    claim_slot(slot, plan, "run-1", state_path=state)
    before = json.loads(state.read_text())
    output = tmp_path / "github-output.txt"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setattr(sys, "argv", [
        "pulse_publication_claim.py", "claim", "--slot", slot,
        "--plan", str(plan), "--run-id", "run-2", "--state", str(state),
    ])
    from pulse_publication_claim import main
    main()
    assert "claimed=false" in output.read_text()
    assert json.loads(state.read_text()) == before
    assert "Duplicate publish blocked" in capsys.readouterr().out


def test_youtube_failure_is_not_hidden_by_platforms_success_only_list(tmp_path):
    plan = make_plan(tmp_path / "plan.json")
    state = tmp_path / "claims.json"
    slot = "pulse-20261202-1343"
    claim_slot(slot, plan, "run-1", state_path=state)
    receipt = make_receipt(tmp_path / "receipt.json", slot=slot,
                           platforms=["tiktok", "facebook_reels"], youtube="failed")
    result = finalize_claim(slot, receipt, state)
    assert result["status"] == "ambiguous"
    assert result["platform_failures"] == ["youtube_shorts=failed"]


# --- Regression: the 2026-12-03 pulse outage (run 47210100264) ------------------
# Two wakes overlapped. Run A published Midway and finalized its row at index 2 of the
# claim array; run B claimed its own story from a stale checkout, and claim_slot then
# reordered the array (unresolved first, completed last). The two diffs both rewrote
# the same JSON region, `git pull --rebase` wrote conflict markers into the file, and
# the next read raised "Expecting property name enclosed in double quotes".

def _claim(slot, event_id, status="claimed", **extra):
    row = {"slot": slot, "event_id": event_id, "story_title": f"Story {event_id}",
           "status": status, "claimed_at_utc": "2026-12-03T21:55:59Z", "run_id": "1",
           "run_attempt": "1", "resolution_note": "note"}
    row.update(extra)
    return row


def test_claim_slot_is_append_only_so_a_concurrent_publish_never_conflicts(tmp_path):
    """The claim must land at the end of the array; reordering rewrote finished rows."""
    state = tmp_path / "claims.json"
    state.write_text(json.dumps({"version": 1, "claims": [
        _claim("pulse-old", "btc:berlin_wall"),
        _claim("pulse-done", "btc:doolittle_raid", "completed"),
    ]}), encoding="utf-8")
    before = [row["slot"] for row in json.loads(state.read_text())["claims"]]

    claim_slot("pulse-new", make_plan(tmp_path / "plan.json", event_id="btc:new"), "run-2", state_path=state)

    slots = [row["slot"] for row in json.loads(state.read_text())["claims"]]
    assert slots == before + ["pulse-new"], "existing rows must not move"


def test_merge_claims_keeps_both_sides_and_never_duplicates_an_identity():
    left = {"version": 1, "claims": [
        _claim("pulse-2155", "btc:battle_of_midway", "ambiguous"),
        _claim("pulse-1234", "btc:castle_bravo", "released_no_upload"),
    ]}
    right = {"version": 1, "claims": [
        _claim("pulse-1720", "btc:doolittle_raid", "completed"),
        _claim("pulse-2155", "btc:some_new_story"),
    ]}
    merged = merge_claims(left, right)
    identities = [(row["slot"], row["event_id"]) for row in merged["claims"]]
    assert len(identities) == len(set(identities))
    assert ("pulse-2155", "btc:battle_of_midway") in identities      # durable lock kept
    assert ("pulse-2155", "btc:some_new_story") in identities        # new claim kept
    assert ("pulse-1720", "btc:doolittle_raid") in identities        # remote history kept


def test_conflict_markers_in_the_claim_file_fail_closed(tmp_path):
    state = tmp_path / "claims.json"
    state.write_text('{\n  "version": 1,\n  "claims": [\n<<<<<<< HEAD\n    {"slot": "a"}\n=======\n'
                     '    {"slot": "b"}\n>>>>>>> origin/main\n  ]\n}\n', encoding="utf-8")
    with pytest.raises(RuntimeError, match="conflict markers"):
        claim_slot("pulse-new", make_plan(tmp_path / "plan.json"), "run-2", state_path=state)
    # finalize() tolerates a broken local copy, but must never trust it either.
    locked = tmp_path / "locked.json"
    locked.write_text(state.read_text(encoding="utf-8"), encoding="utf-8")
    result = finalize_claim("pulse-new", tmp_path / "missing.json", locked)
    assert result["updated"] is False


def test_finalize_recovers_when_the_local_copy_was_left_unparseable(tmp_path):
    """The publisher already shipped; finalize must still record the receipt."""
    slot, event = "pulse-2155", "btc:battle_of_midway"
    state = tmp_path / "claims.json"
    state.write_text("<<<<<<< HEAD\n{ broken\n", encoding="utf-8")     # left by a failed rebase
    remote = tmp_path / "remote.json"
    remote.write_text(json.dumps({"version": 1, "claims": [_claim(slot, event)]}), encoding="utf-8")
    receipt = make_receipt(tmp_path / "receipt.json", slot=slot, event_id=event)

    result = finalize_claim(slot, receipt, state, remote)

    assert result["updated"] is True
    assert result["status"] == "completed"
    assert json.loads(state.read_text())["claims"][0]["status"] == "completed"


def test_finalize_merges_remote_locks_so_one_claim_is_finalized_once(tmp_path):
    slot, event = "pulse-2155", "btc:battle_of_midway"
    state = tmp_path / "claims.json"
    state.write_text(json.dumps({"version": 1, "claims": [
        _claim(slot, event),
        _claim("pulse-1720", "btc:doolittle_raid", "completed"),
    ]}), encoding="utf-8")
    remote = tmp_path / "remote.json"
    remote.write_text(json.dumps({"version": 1, "claims": [
        _claim(slot, "btc:other_story"),                            # another overlapping wake
        _claim("pulse-1720", "btc:doolittle_raid", "completed"),
    ]}), encoding="utf-8")
    receipt = make_receipt(tmp_path / "receipt.json", slot=slot, event_id=event)

    result = finalize_claim(slot, receipt, state, remote)

    assert result["status"] == "completed"
    stored = json.loads(state.read_text())["claims"]
    assert {row["event_id"] for row in stored} == {event, "btc:other_story", "btc:doolittle_raid"}
    # A second finalize must not resurrect or double-finalize the same claim.
    again = finalize_claim(slot, receipt, state, remote)
    assert again["updated"] is False
    assert "already" in again["reason"]


def test_export_exclusions_refuses_a_corrupt_lock_instead_of_generating(tmp_path, monkeypatch):
    state = tmp_path / "claims.json"
    state.write_text("<<<<<<< HEAD\n{ broken\n", encoding="utf-8")
    output = tmp_path / "exclude.json"
    monkeypatch.setattr(sys, "argv", [
        "pulse_publication_claim.py", "export-exclusions", "--state", str(state),
        "--output", str(output),
    ])
    from pulse_publication_claim import main
    with pytest.raises(SystemExit) as exit_info:
        main()
    assert exit_info.value.code == 1
    assert not output.exists()


# --- Owner resolution of an ambiguous claim -------------------------------------

def test_resolution_tool_completes_an_ambiguous_claim_with_recorded_evidence(tmp_path):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
    import resolve_pulse_claim as resolver

    state = tmp_path / "claims.json"
    state.write_text(json.dumps({"version": 1, "claims": [_claim(
        "pulse-2155", "btc:battle_of_midway", "ambiguous",
        platform_post_ids={"tiktok": "tt-1", "facebook_reels": "fb-1", "youtube_shorts": None},
        platform_failures=["youtube_shorts=skipped_book_endcard_failed"],
    )]}), encoding="utf-8")

    result = resolver.resolve(state, "pulse-2155", "Midway", "completed",
                              "TikTok and Facebook are live; YouTube was skipped, not failed.",
                              ["tiktok", "facebook_reels"], "owner", "btc:battle_of_midway")

    assert result["status_after"] == "completed"
    row = json.loads(state.read_text())["claims"][0]
    assert row["status"] == "completed"
    assert row["resolved_by"] == "owner"
    assert row["resolution_evidence"]["live_platforms_with_post_ids"] == {
        "tiktok": "tt-1", "facebook_reels": "fb-1"}
    # The story stays excluded so it can never be generated and published again.
    assert row["event_id"] == "btc:battle_of_midway"


@pytest.mark.parametrize("slot,status,platforms", [
    ("pulse-2155", "ambiguous", ["youtube_shorts"]),      # no post id to prove anything
    ("pulse-old", "completed", ["tiktok"]),               # nothing left to decide
])
def test_resolution_tool_refuses_unsafe_resolutions(tmp_path, slot, status, platforms):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
    import resolve_pulse_claim as resolver

    state = tmp_path / "claims.json"
    state.write_text(json.dumps({"version": 1, "claims": [_claim(
        "pulse-2155" if slot == "pulse-2155" else "pulse-old", "btc:x", status,
        platform_post_ids={"tiktok": "tt-1", "facebook_reels": "fb-1", "youtube_shorts": None},
    )]}), encoding="utf-8")
    with pytest.raises(SystemExit):
        resolver.resolve(state, slot, "", "completed", "why", platforms, "owner", "btc:x")


def _resolver():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
    import resolve_pulse_claim
    return resolve_pulse_claim


def test_a_claimed_row_can_only_be_released_with_publisher_skipped_evidence(tmp_path):
    """Run 46928427705: the claim step failed and the publisher never ran (castle_bravo precedent)."""
    resolver = _resolver()
    state = tmp_path / "claims.json"
    state.write_text(json.dumps({"version": 1, "claims": [_claim(
        "pulse-peak-lunch", "btc:berlin_wall", "claimed", run_id="46928427705")]}), encoding="utf-8")

    with pytest.raises(SystemExit, match="publisher-skipped"):
        resolver.resolve(state, "pulse-peak-lunch", "", "released_no_upload", "why", [], "owner",
                         "btc:berlin_wall")
    with pytest.raises(SystemExit, match="released_no_upload"):
        resolver.resolve(state, "pulse-peak-lunch", "", "completed", "why", ["tiktok"], "owner",
                         "btc:berlin_wall", publisher_skipped="run 46928427705: skipped")

    result = resolver.resolve(state, "pulse-peak-lunch", "", "released_no_upload", "why", [], "owner",
                              "btc:berlin_wall", publisher_skipped="run 46928427705: publisher step = skipped")
    assert result["status_after"] == "released_no_upload"
    row = json.loads(state.read_text())["claims"][0]
    assert row["resolution_evidence"]["publisher_never_ran"] == "run 46928427705: publisher step = skipped"
    assert row["resolution_evidence"]["claim_run_id"] == "46928427705"
    # Still excluded from generation, exactly like a published story.
    assert row["event_id"] == "btc:berlin_wall"


def test_completed_resolution_requires_a_verified_live_platform(tmp_path):
    resolver = _resolver()
    state = tmp_path / "claims.json"
    state.write_text(json.dumps({"version": 1, "claims": [_claim(
        "pulse-x", "btc:x", "ambiguous", platform_post_ids={"tiktok": None})]}), encoding="utf-8")
    with pytest.raises(SystemExit, match="at least one verified live platform"):
        resolver.resolve(state, "pulse-x", "", "completed", "why", [], "owner", "btc:x")


# --- Deadlock: a claim whose push failed (btc:berlin_wall, 11 hours stuck) -------

def test_unpushed_claim_is_released_only_for_its_own_run_and_story(tmp_path):
    from pulse_publication_claim import release_unpushed_claim

    state = tmp_path / "claims.json"
    state.write_text(json.dumps({"version": 1, "claims": [
        _claim("slot-1", "btc:ghost", "claimed", run_id="555")]}), encoding="utf-8")

    assert release_unpushed_claim("slot-1", "btc:ghost", "111", state)["released"] is False
    assert release_unpushed_claim("slot-1", "btc:other", "555", state)["released"] is False
    assert release_unpushed_claim("other-slot", "btc:ghost", "555", state)["released"] is False
    assert json.loads(state.read_text())["claims"][0]["status"] == "claimed"

    result = release_unpushed_claim("slot-1", "btc:ghost", "555", state)
    assert result["released"] is True
    row = json.loads(state.read_text())["claims"][0]
    assert row["status"] == "released_no_upload"
    assert row["resolution_evidence"]["release_trigger"] == "claim-push-failed"


def test_an_unpushed_claim_no_longer_blocks_the_next_story(tmp_path):
    """The berlin_wall deadlock: release, then a different story must be claimable."""
    from pulse_publication_claim import release_unpushed_claim

    state = tmp_path / "claims.json"
    release_unpushed_claim("slot-1", "btc:ghost", "555", state) if state.exists() else None
    claim_slot("slot-1", make_plan(tmp_path / "p1.json", event_id="btc:ghost"), "555", state_path=state)
    release_unpushed_claim("slot-1", "btc:ghost", "555", state)
    row = claim_slot("slot-2", make_plan(tmp_path / "p2.json", event_id="btc:next"), "556", state_path=state)
    assert row["event_id"] == "btc:next"
    states = [r["status"] for r in json.loads(state.read_text())["claims"]]
    assert states == ["released_no_upload", "claimed"]


def test_receipt_confirms_detects_an_upload_for_an_unpushed_claim(tmp_path):
    from pulse_publication_claim import receipt_confirms_upload

    receipt = make_receipt(tmp_path / "r.json", slot="slot-1", event_id="btc:ghost")
    assert receipt_confirms_upload(receipt, "slot-1", "btc:ghost") is True
    assert receipt_confirms_upload(receipt, "slot-1", "btc:other") is False
    assert receipt_confirms_upload(receipt, "slot-2", "btc:ghost") is False
    assert receipt_confirms_upload(tmp_path / "missing.json", "slot-1", "btc:ghost") is False


# --- Stale locks: a failed platform call must never silently deadlock ------------

def test_a_fresh_claim_is_not_reported_stale():
    from pulse_publication_claim import stale_claims
    now = dt.datetime(2026, 12, 4, 12, 0, tzinfo=dt.timezone.utc)
    fresh = _claim("s", "btc:x")
    fresh["claimed_at_utc"] = "2026-12-04T10:00:00Z"
    assert stale_claims([fresh], now) == []


def test_an_old_claim_is_reported_stale_with_its_age():
    from pulse_publication_claim import stale_claims
    now = dt.datetime(2026, 12, 4, 12, 0, tzinfo=dt.timezone.utc)
    old = _claim("s", "btc:x")
    old["claimed_at_utc"] = "2026-12-03T01:00:00Z"        # 35 h
    rows = stale_claims([old], now)
    assert len(rows) == 1
    assert rows[0]["age_hours"] == 35.0
    assert rows[0]["event_id"] == "btc:x"


def test_finished_claims_are_never_stale():
    from pulse_publication_claim import stale_claims
    now = dt.datetime(2026, 12, 4, 12, 0, tzinfo=dt.timezone.utc)
    done = _claim("s", "btc:x", "completed")
    done["claimed_at_utc"] = "2026-12-01T00:00:00Z"
    released = _claim("s", "btc:y", "released_no_upload")
    released["claimed_at_utc"] = "2026-12-01T00:00:00Z"
    assert stale_claims([done, released], now) == []


def test_the_watchdog_alerts_on_a_stale_lock():
    import cron_publish_watchdog as watchdog
    now = dt.datetime(2026, 12, 4, 12, 0, tzinfo=dt.timezone.utc)
    history = [{"id": "btc:a", "accepted_at_utc": "2026-12-04T10:00:00Z"}]
    stuck = _claim("s", "btc:stuck")
    stuck["claimed_at_utc"] = "2026-12-03T01:00:00Z"
    result = watchdog.inspect(history, now, claims=[stuck])
    assert result["alert"] is True
    assert result["stale_lock_count"] == 1
    assert "btc:stuck" in result["alert_reason"]

    healthy = watchdog.inspect(history, now, claims=[])
    assert healthy["stale_lock_count"] == 0
    assert "stale" not in healthy["alert_reason"].lower()


# --- Policy skips must not deadlock (btc:apollo_13, 2026-12-04) --------------------

@pytest.mark.parametrize("youtube_status", ["skipped_peak_quota_reserve", "skipped_daily_quota_cap"])
def test_a_deliberate_youtube_quota_skip_completes_the_claim(tmp_path, youtube_status):
    """The YouTube cap is the owner's own policy, not an incident: never lock on it."""
    state = tmp_path / "claims.json"
    slot = "pulse-20261204-0201"
    claim_slot(slot, make_plan(tmp_path / "plan.json", event_id="btc:apollo_13"), "1", state_path=state)
    receipt = make_receipt(tmp_path / "r.json", slot=slot, event_id="btc:apollo_13", youtube=youtube_status)

    result = finalize_claim(slot, receipt, state)

    assert result["status"] == "completed"
    assert result["platform_failures"] == []
    assert result["platform_policy_skips"] == [f"youtube_shorts={youtube_status}"]
    row = json.loads(state.read_text())["claims"][0]
    assert row["platform_policy_skips"] == [f"youtube_shorts={youtube_status}"]
    # The story/slot can never be published twice, but it is not stuck either.
    with pytest.raises(RuntimeError, match="Duplicate publish blocked"):
        claim_slot(slot, make_plan(tmp_path / "p2.json", event_id="btc:apollo_13"), "2", state_path=state)


def test_a_real_youtube_failure_still_locks_the_claim(tmp_path):
    """Only an explicit policy skip is forgiven; anything else stays fail-closed."""
    state = tmp_path / "claims.json"
    slot = "pulse-20261204-0201"
    claim_slot(slot, make_plan(tmp_path / "plan.json"), "1", state_path=state)
    receipt = make_receipt(tmp_path / "r.json", slot=slot, youtube="skipped_book_endcard_failed")
    result = finalize_claim(slot, receipt, state)
    assert result["status"] == "ambiguous"
    assert result["platform_failures"] == ["youtube_shorts=skipped_book_endcard_failed"]


def test_merge_claims_never_regresses_a_finalized_or_resolved_claim_to_claimed():
    """A stale concurrent checkout holding status='claimed' must never overwrite completed/ambiguous/released."""
    stale_local = {"version": 1, "claims": [
        _claim("pulse-1", "btc:done", "claimed"),
        _claim("pulse-2", "btc:partial", "claimed"),
        _claim("pulse-3", "btc:released", "claimed"),
    ]}
    progressed_remote = {"version": 1, "claims": [
        _claim("pulse-1", "btc:done", "completed", platform_post_ids={"tiktok": "tt-1"}),
        _claim("pulse-2", "btc:partial", "ambiguous", platform_failures=["youtube_shorts=failed"]),
        _claim("pulse-3", "btc:released", "released_no_upload"),
    ]}
    merged = merge_claims(stale_local, progressed_remote)
    by_slot = {row["slot"]: row for row in merged["claims"]}
    assert by_slot["pulse-1"]["status"] == "completed"
    assert by_slot["pulse-1"]["platform_post_ids"] == {"tiktok": "tt-1"}
    assert by_slot["pulse-2"]["status"] == "ambiguous"
    assert by_slot["pulse-3"]["status"] == "released_no_upload"

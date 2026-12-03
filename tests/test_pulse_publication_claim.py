import json
import sys

import pytest

from pulse_publication_claim import claim_slot, finalize_claim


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

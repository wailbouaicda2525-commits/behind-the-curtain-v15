from production_variety import (
    EDIT_TEMPLATES,
    VOICE_PROFILES,
    choose_edit_template,
    choose_voice_profile,
)


def test_catalogs_contain_twenty_unique_voice_and_edit_options():
    assert len(VOICE_PROFILES) == 20
    assert len({row["id"] for row in VOICE_PROFILES}) == 20
    assert len({row["voice"] for row in VOICE_PROFILES}) == 20
    assert len(EDIT_TEMPLATES) == 20
    assert len({row["id"] for row in EDIT_TEMPLATES}) == 20
    assert all(row["clip_order"][0] == 0 for row in EDIT_TEMPLATES)  # first shot stays exact-story archive


def test_all_twenty_voice_profiles_cycle_before_any_repeat():
    history = []
    selected = []
    for index in range(20):
        profile = choose_voice_profile(f"btc:story-{index}", history)
        assert profile["id"] not in {row.get("voice_profile_id") for row in history[-19:]}
        selected.append(profile["id"])
        history.append({"voice_profile_id": profile["id"]})
    assert len(set(selected)) == 20
    next_profile = choose_voice_profile("btc:story-20", history)
    assert next_profile["id"] not in {row["voice_profile_id"] for row in history[-19:]}


def test_all_twenty_montage_templates_cycle_before_any_repeat():
    history = []
    selected = []
    for index in range(20):
        template = choose_edit_template(f"btc:story-{index}", history)
        assert template["id"] not in {row.get("edit_template_id") for row in history[-19:]}
        selected.append(template["id"])
        history.append({"edit_template_id": template["id"]})
    assert len(set(selected)) == 20
    next_template = choose_edit_template("btc:story-20", history)
    assert next_template["id"] not in {row["edit_template_id"] for row in history[-19:]}


def test_legacy_history_reserves_the_previous_default_voice_and_edit():
    legacy = [{"id": "btc:old-story", "accepted_at_utc": "2026-11-30T10:00:00Z"}]
    assert choose_voice_profile("btc:new-story", legacy)["id"] != "gb-ryan"
    assert choose_edit_template("btc:new-story", legacy)["id"] != "archive-cut-01"


def test_selection_is_reproducible_for_a_story_and_recent_history():
    history = [{"voice_profile_id": "gb-ryan", "edit_template_id": "archive-cut-01"}]
    assert choose_voice_profile("btc:able_archer", history) == choose_voice_profile("btc:able_archer", history)
    assert choose_edit_template("btc:able_archer", history) == choose_edit_template("btc:able_archer", history)


def test_montage_presets_keep_safe_clip_durations_and_valid_still_orders():
    for template in EDIT_TEMPLATES:
        assert 5.0 <= template["clip_seconds"] <= 9.0
        assert sorted(template["clip_order"]) == [0, 1, 2, 3]
        assert sorted(template["still_order"]) == list(range(7))
        assert template["still_motion"] in {"slow_push", "slow_pull", "gentle_left", "gentle_right"}

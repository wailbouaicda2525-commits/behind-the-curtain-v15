"""One unique on-video hook per story — the guarantee the overlay depends on."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pulse_hook as hooks

APOLLO = {"id": "btc:apollo_13", "year": "1970", "location": "Houston",
          "hook_hint": "An oxygen tank explodes 200,000 miles from Earth"}
APOLLO_SCRIPT = {"title": "Houston, We Have a Problem",
                 "narration": "An oxygen tank explodes 200,000 miles from Earth. "
                              "Three men are left breathing from a thin machine."}
MIDWAY = {"id": "btc:midway", "year": "1942", "location": "Pacific",
          "hook_hint": "Four Japanese carriers burn in five minutes"}
MIDWAY_SCRIPT = {"title": "Midway", "narration": "Four Japanese carriers burn in five minutes."}


def test_a_story_always_gets_a_hook_from_its_own_facts():
    hook = hooks.build_hook(APOLLO, APOLLO_SCRIPT, [])
    assert hook
    assert "1970" in hook or "Oxygen" in hook
    assert "\n" not in hook


def test_two_different_stories_never_share_a_hook():
    first = hooks.build_hook(APOLLO, APOLLO_SCRIPT, [])
    second = hooks.build_hook(MIDWAY, MIDWAY_SCRIPT, [{"id": "btc:apollo_13", "video_hook": first}])
    assert second != first
    assert hooks._similar(first, second) < 0.2


def test_the_same_story_keeps_its_hook_when_rendered_again():
    """A re-render must not drift: the hook belongs to the story, not the call."""
    first = hooks.build_hook(APOLLO, APOLLO_SCRIPT, [])
    again = hooks.build_hook(APOLLO, APOLLO_SCRIPT, [{"id": "btc:apollo_13", "video_hook": first}])
    assert again == first


def test_a_collision_with_a_published_hook_moves_to_another_structure():
    apollo_hook = hooks.build_hook(APOLLO, APOLLO_SCRIPT, [])
    # A different story whose detail is identical must not repeat the line.
    clone = {"id": "btc:other", "year": "1970", "location": "Houston",
             "hook_hint": APOLLO["hook_hint"]}
    clone_hook = hooks.build_hook(clone, APOLLO_SCRIPT, [{"id": "btc:apollo_13", "video_hook": apollo_hook}])
    assert clone_hook != apollo_hook


def test_a_story_without_facts_returns_nothing_rather_than_a_template():
    assert hooks.build_hook({"id": "btc:empty"}, {"title": "", "narration": ""}, []) == ""


def test_hook_fits_the_overlay_line_budget():
    long_story = {"id": "btc:sub", "year": "1962", "location": "Cuba",
                  "hook_hint": "A Soviet submarine commander refused to launch a nuclear "
                               "torpedo while three officers aboard believed the war had begun"}
    hook = hooks.build_hook(long_story, {"title": "", "narration": ""}, [])
    assert hook
    assert len(hook) <= 78, "a hook longer than this cannot be read in one glance"


def test_similarity_ignores_word_order_but_counts_new_facts():
    assert hooks._similar("Oxygen tank explodes at 200,000 miles",
                          "200,000 miles: oxygen tank explodes") > 0.8
    assert hooks._similar("Four Japanese carriers burn", "Oxygen tank explodes 200,000 miles") < 0.2

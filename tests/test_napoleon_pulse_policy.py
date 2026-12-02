"""Regular 4–5 h pulse plus US lunch/dinner peaks — clock policy, publisher guard, workflow wiring."""
import datetime as dt
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import napoleon_pulse_schedule as pulse
import v41_napoleon_story_publish as story_publisher

ROOT = Path(__file__).resolve().parents[1]
UTC = dt.timezone.utc
WORKFLOW = ROOT / ".github/workflows/napoleon_vvs_pulse.yml"
OLD_WORKFLOW = ROOT / ".github/workflows/napoleon_vvs.yml"


class PulseClockTests(unittest.TestCase):
    def test_never_published_uses_the_next_daily_slot_not_an_immediate_post(self):
        day = dt.date(2026, 12, 1)
        event = pulse._daily_events(day)[0]
        now = event["target"] - dt.timedelta(minutes=pulse.BUILD_LEAD_MINUTES)
        result = pulse.resolve_pulse([], now)
        self.assertEqual(result["due"], "true")
        self.assertEqual(result["wait_seconds"], pulse.BUILD_LEAD_MINUTES * 60)
        self.assertEqual(result["last_publish_utc"], "")
        self.assertEqual(result["publication_key"], event["key"])
        self.assertEqual(result["daily_post_count"], 6)

    def test_daily_plan_has_six_deterministic_slots_minimum_gap_and_two_fixed_peaks(self):
        day = dt.date(2026, 12, 2)
        events = pulse._daily_events(day)
        self.assertEqual(len(events), 6)
        self.assertEqual(events, pulse._daily_events(day))
        kinds = [event["kind"] for event in events]
        self.assertEqual(kinds.count("random"), 4)
        self.assertEqual(kinds.count("peak_lunch"), 1)
        self.assertEqual(kinds.count("peak_dinner"), 1)
        minutes = sorted(event["target"].astimezone(pulse.EASTERN).hour * 60 +
                         event["target"].astimezone(pulse.EASTERN).minute for event in events)
        gaps = [b - a for a, b in zip(minutes, minutes[1:])] + [minutes[0] + 1440 - minutes[-1]]
        self.assertGreaterEqual(min(gaps), pulse.MIN_PUBLISH_GAP_MINUTES)
        self.assertEqual(len({event["key"] for event in events}), 6)

    def test_interval_is_between_four_and_five_hours_and_deterministic(self):
        history = [{"id": "btc:east_berlin", "accepted_at_utc": "2026-12-01T10:56:03+00:00"}]
        target, minutes, seed = pulse.next_target(history)
        self.assertTrue(240 <= minutes <= 300)
        self.assertEqual(target, dt.datetime(2026, 12, 1, 10, 56, 3, tzinfo=UTC) + dt.timedelta(minutes=minutes))
        # every pulse agrees on the same target until a new story lands
        self.assertEqual(pulse.next_target(history), (target, minutes, seed))
        self.assertEqual(pulse.interval_minutes(seed), minutes)
        # the pseudo-random part really spans the whole 0..60 min range over many seeds
        spread = {pulse.interval_minutes(f"btc:story-{i}") - 240 for i in range(400)}
        self.assertEqual(min(spread), 0)
        self.assertEqual(max(spread), 60)

    def test_owner_publish_now_is_due_immediately_and_reseeds_the_interval(self):
        now = dt.datetime(2026, 12, 1, 10, 12, tzinfo=UTC)
        history = [{"id": "btc:east_berlin", "accepted_at_utc": "2026-12-01T07:56:03+00:00"}]
        self.assertEqual(pulse.resolve_pulse(history, now)["due"], "false")        # 2.3 h after the last story
        forced = pulse.resolve_pulse(history, now, force=True)
        self.assertEqual(forced["due"], "true")
        self.assertEqual(forced["forced"], "true")
        self.assertEqual(forced["wait_seconds"], 0)
        self.assertEqual(forced["target_utc"], now.isoformat().replace("+00:00", "Z"))
        self.assertEqual(forced["slot"], "pulse-now-20261201-1112")
        scheduled = pulse.resolve_pulse(history, now)
        self.assertIn(scheduled["kind"], {"random", "peak_lunch", "peak_dinner"})
        self.assertTrue(scheduled["publication_key"])
        self.assertGreaterEqual(scheduled["wait_seconds"], 0)

    def test_daily_slot_is_due_only_inside_the_build_lead(self):
        history = [{"id": "btc:last", "accepted_at_utc": "2026-12-02T12:00:00Z"}]
        target = dt.datetime(2026, 12, 2, 17, 0, tzinfo=UTC)  # noon Eastern lunch slot
        early = target - dt.timedelta(minutes=pulse.BUILD_LEAD_MINUTES + 1)
        self.assertEqual(pulse.resolve_pulse(history, early)["due"], "false")
        edge = target - dt.timedelta(minutes=pulse.BUILD_LEAD_MINUTES)
        self.assertEqual(pulse.resolve_pulse(history, edge)["due"], "true")
        late = target + dt.timedelta(minutes=10)
        result = pulse.resolve_pulse(history, late)
        self.assertEqual(result["due"], "true")
        self.assertEqual(result["wait_seconds"], 0)
        self.assertEqual(result["publication_key"], "peak-lunch-2026-12-02")

    def test_lunch_peak_takes_priority_over_a_regular_target_inside_three_hours(self):
        # 07:00 ET last post; its next 4–5 h target is close to the noon lunch slot.
        history = [{"id": "btc:last", "accepted_at_utc": "2026-12-02T12:00:00Z"}]
        now = dt.datetime(2026, 12, 2, 16, 35, tzinfo=UTC)  # 11:35 ET, first cron wake in build lead
        result = pulse.resolve_pulse(history, now)
        self.assertEqual(result["kind"], "peak_lunch")
        self.assertEqual(result["publication_key"], "peak-lunch-2026-12-02")
        self.assertEqual(result["target_eastern"], "2026-12-02 12:00 EST")
        self.assertEqual(result["due"], "true")

    def test_peak_slot_shifts_to_preserve_three_hour_minimum(self):
        # A 09:30 ET post cannot be followed until 12:30 ET; keep the lunch slot if still
        # within its recovery window rather than violating the spacing guard.
        history = [{"id": "btc:last", "accepted_at_utc": "2026-12-02T14:30:00Z"}]
        now = dt.datetime(2026, 12, 2, 16, 45, tzinfo=UTC)
        result = pulse.resolve_pulse(history, now)
        self.assertEqual(result["kind"], "peak_lunch")
        self.assertEqual(result["target_eastern"], "2026-12-02 12:30 EST")
        self.assertEqual(result["target_utc"], "2026-12-02T17:30:00Z")

    def test_eastern_dinner_slot_is_independent_and_daily_slot_is_not_repeated(self):
        history = [
            {"id": "btc:lunch", "accepted_at_utc": "2026-12-02T17:00:00Z",
             "publication_key": "peak-lunch-2026-12-02"},
            {"id": "btc:last", "accepted_at_utc": "2026-12-02T19:00:00Z"},
        ]
        result = pulse.resolve_pulse(history, dt.datetime(2026, 12, 2, 22, 35, tzinfo=UTC))
        self.assertEqual(result["kind"], "peak_dinner")
        self.assertEqual(result["publication_key"], "peak-dinner-2026-12-02")
        self.assertEqual(result["target_eastern"], "2026-12-02 18:00 EST")

    def test_legacy_post_already_in_lunch_window_counts_toward_that_daily_peak(self):
        history = [{"id": "btc:legacy-lunch", "accepted_at_utc": "2026-12-02T17:19:00Z"}]
        result = pulse.resolve_pulse(history, dt.datetime(2026, 12, 2, 18, 0, tzinfo=UTC))
        self.assertNotEqual(result["publication_key"], "peak-lunch-2026-12-02")
        self.assertEqual(result["kind"], "peak_dinner")

    def test_latest_publish_prefers_the_newest_stamp_and_skips_bad_rows(self):
        history = [
            {"id": "a", "release_at_utc": "2026-11-30T23:30:00Z"},
            {"id": "b", "accepted_at_utc": "2026-12-01T10:56:03+00:00"},
            {"id": "c", "accepted_at_utc": "garbage"},
            {"id": "d"},
        ]
        last, last_id = pulse.latest_publish(history)
        self.assertEqual(last_id, "b")
        self.assertEqual(last, dt.datetime(2026, 12, 1, 10, 56, 3, tzinfo=UTC))

    def test_a_nominal_future_release_time_never_delays_the_pulse(self):
        history = [
            {"id": "btc:project_azorian", "accepted_at_utc": "2026-11-30T20:32:47Z",
             "release_at_utc": "2026-12-03T01:00:00Z"},
            {"id": "btc:east_berlin", "accepted_at_utc": "2026-12-01T10:56:03Z",
             "release_at_utc": "2026-11-30T23:30:00Z"},
        ]
        last, last_id = pulse.latest_publish(history)
        self.assertEqual(last_id, "btc:east_berlin")                      # the real publication, not the Dec 3 queue time
        self.assertEqual(last, dt.datetime(2026, 12, 1, 10, 56, 3, tzinfo=UTC))
        target, minutes, _seed = pulse.next_target(history)
        self.assertTrue(240 <= minutes <= 300)
        self.assertEqual(target - last, dt.timedelta(minutes=minutes))
        # a row that only knows its nominal release time still counts as published
        self.assertEqual(pulse.latest_publish([{"id": "old", "release_at_utc": "2026-11-29T20:00:00Z"}])[0],
                         dt.datetime(2026, 11, 29, 20, 0, tzinfo=UTC))

    def test_publisher_guard_blocks_anything_closer_than_the_minimum(self):
        now = dt.datetime(2026, 12, 1, 13, 0, tzinfo=UTC)
        history = [{"id": "btc:east_berlin", "accepted_at_utc": "2026-12-01T10:56:03+00:00"}]
        self.assertTrue(pulse.too_soon(history, now, min_hours=4.0)[0])
        self.assertFalse(pulse.too_soon(history, now + dt.timedelta(hours=2), min_hours=4.0)[0])
        self.assertFalse(pulse.too_soon([], now, min_hours=4.0)[0])
        self.assertFalse(pulse.too_soon(history, now, min_hours=0)[0])
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(story_publisher.MIN_INTERVAL_ENV, None)
            self.assertEqual(story_publisher.min_publish_interval_hours(), 4.0)
        with mock.patch.dict(os.environ, {story_publisher.MIN_INTERVAL_ENV: "0"}, clear=False):
            self.assertEqual(story_publisher.min_publish_interval_hours(), 0.0)
        with mock.patch.dict(os.environ, {story_publisher.MIN_INTERVAL_ENV: "abc"}, clear=False):
            self.assertEqual(story_publisher.min_publish_interval_hours(), 4.0)

    def test_publish_story_refuses_a_second_story_inside_the_interval_before_any_network_call(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            video = root / "story.mp4"
            video.write_bytes(b"0" * 64)
            (root / "plan.json").write_text(json.dumps({"created": True, "item": {
                "asset_local_path": str(video), "title": "t", "caption": "c", "content_id": "x",
                "history_entry": {"id": "btc:new_story"}, "qa": {"story_topic": "New", "production_system": "NAPOLEON VVS"},
            }}), encoding="utf-8")
            history_path = root / "history.json"
            history_path.write_text(json.dumps([{"id": "btc:east_berlin", "accepted_at_utc": dt.datetime.now(UTC).isoformat()}]),
                                    encoding="utf-8")
            with (
                mock.patch.object(story_publisher, "assert_authorized"),
                mock.patch.object(story_publisher, "validate_plan", return_value=({"title": "t", "caption": "c", "content_id": "x",
                                                                                    "history_entry": {"id": "btc:new_story"}, "qa": {}},
                                                                                   video, {"frames": 2160})),
                mock.patch.object(story_publisher, "resolve_tiktok_channel") as route,
                self.assertRaisesRegex(RuntimeError, "minimum publish interval"),
            ):
                story_publisher.publish_story(root / "plan.json", story_publisher.CONFIRM, True, history_path, root / "r.json")
            route.assert_not_called()


class PulseWorkflowPolicyTests(unittest.TestCase):
    def test_pulse_workflow_uses_cron_api_and_publishes_only_when_due(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("name: NAPOLEON VVS — Endless Pulse", workflow)
        self.assertIn("US lunch/dinner peaks", workflow)
        self.assertNotIn("  schedule:", workflow)
        self.assertNotIn("- cron:", workflow)
        self.assertIn("sole automatic", workflow)
        self.assertIn("external_cron:", workflow)
        self.assertIn("workflow_dispatch", workflow)
        self.assertIn("napoleon_pulse_schedule.py", workflow)
        self.assertEqual(workflow.count("steps.pulse.outputs.due == 'true'"), 9)
        self.assertIn("steps.claim.outputs.claimed == 'true'", workflow)
        self.assertIn("Durably claim this slot/story before any platform upload", workflow)
        self.assertIn("pulse_publication_claim.py claim", workflow)
        self.assertIn("pulse_publication_claim.py finalize", workflow)
        self.assertIn("--history state/napoleon_vvs_history.json", workflow)
        self.assertIn("--exclude-history state/napoleon_vvs_history_ch2.json", workflow)
        self.assertIn("NAPOLEON_MIN_PUBLISH_INTERVAL_HOURS: ${{ inputs.publish_now == true && '0' || '3' }}", workflow)
        self.assertIn("V41_NAPOLEON_YOUTUBE_SHORTS_DAILY_CAP: '5'", workflow)
        self.assertIn("PULSE_KIND: ${{ steps.pulse.outputs.kind }}", workflow)
        self.assertIn("PULSE_PUBLICATION_KEY: ${{ steps.pulse.outputs.publication_key }}", workflow)
        self.assertIn("12:00/18:00", workflow)
        self.assertIn("daily_post_count", workflow)
        self.assertIn("publish_now:", workflow)                                   # owner-authorized immediate publish
        self.assertIn("PULSE_FORCE: ${{ inputs.publish_now }}", workflow)
        self.assertIn("external_cron:", workflow)
        self.assertIn("inputs.external_cron", workflow)
        self.assertIn("external cron is wake-up only", workflow)
        self.assertIn("group: napoleon-vvs-pulse", workflow)
        self.assertIn("V41_NAPOLEON_TIKTOK_ONEFRAME_COVER_ENABLED: '1'", workflow)
        self.assertNotIn("*COVER*", workflow)
        # The superseded fixed-slot workflow is removed from the active project.
        self.assertFalse(OLD_WORKFLOW.exists())
        publisher = (ROOT / "v41_napoleon_story_publish.py").read_text(encoding="utf-8")
        self.assertIn('MIN_INTERVAL_ENV = "NAPOLEON_MIN_PUBLISH_INTERVAL_HOURS"', publisher)
        self.assertIn("pulse_too_soon(history", publisher)


if __name__ == "__main__":
    unittest.main()

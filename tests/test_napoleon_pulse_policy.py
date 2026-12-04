"""3x daily US morning, lunch & dinner pulse — clock policy, publisher guard, workflow wiring."""
import datetime as dt
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

import napoleon_pulse_schedule as pulse
import v41_napoleon_story_publish as story_publisher

ROOT = Path(__file__).resolve().parents[1]
UTC = dt.timezone.utc
EASTERN = ZoneInfo("America/New_York")
WORKFLOW = ROOT / ".github/workflows/napoleon_vvs_pulse.yml"
OLD_WORKFLOW = ROOT / ".github/workflows/napoleon_vvs.yml"


class PulseClockTests(unittest.TestCase):
    def test_daily_slots_cover_morning_lunch_and_dinner_us_eastern(self):
        day = dt.date(2026, 12, 4)
        slots = pulse.daily_slots_for_date(day)
        self.assertEqual(pulse.DAILY_POST_COUNT, 3)
        self.assertEqual([s["kind"] for s in slots], ["peak_morning", "peak_lunch", "peak_dinner"])
        self.assertEqual([s["key"] for s in slots], [
            "peak-morning-2026-12-04",
            "peak-lunch-2026-12-04",
            "peak-dinner-2026-12-04",
        ])
        eastern_times = [(s["target"].astimezone(EASTERN).hour, s["target"].astimezone(EASTERN).minute) for s in slots]
        self.assertEqual(eastern_times, [(8, 0), (12, 30), (18, 30)])
        # DST summer day still lands at 08:00, 12:30, 18:30 America/New_York
        summer = pulse.daily_slots_for_date(dt.date(2026, 7, 15))
        summer_et = [(s["target"].astimezone(EASTERN).hour, s["target"].astimezone(EASTERN).minute) for s in summer]
        self.assertEqual(summer_et, [(8, 0), (12, 30), (18, 30)])

    def test_never_published_targets_next_us_meal_slot_and_fires_inside_window(self):
        # 10:00 UTC = 05:00 EST -> waits for 08:00 EST (13:00 UTC)
        early = dt.datetime(2026, 12, 4, 10, 0, tzinfo=UTC)
        res_early = pulse.resolve_pulse([], early)
        self.assertEqual(res_early["due"], "false")
        self.assertEqual(res_early["kind"], "peak_morning")
        self.assertEqual(res_early["publication_key"], "peak-morning-2026-12-04")
        self.assertEqual(res_early["target_utc"], "2026-12-04T13:00:00Z")
        self.assertEqual(res_early["daily_post_count"], 3)

        # 12:45 UTC = 07:45 EST (15 min before 08:00 EST, inside BUILD_LEAD_MINUTES=25) -> due=true
        lead = dt.datetime(2026, 12, 4, 12, 45, tzinfo=UTC)
        res_lead = pulse.resolve_pulse([], lead)
        self.assertEqual(res_lead["due"], "true")
        self.assertEqual(res_lead["target_utc"], "2026-12-04T13:00:00Z")
        self.assertEqual(res_lead["slot"], "pulse-peak-morning-2026-12-04")

    def test_morning_post_advances_to_lunch_then_dinner_then_next_morning(self):
        history = [{"id": "btc:morning", "accepted_at_utc": "2026-12-04T12:57:00Z"}]  # 07:57 EST
        target, gap, key = pulse.next_target(history)
        self.assertEqual(key, "peak-lunch-2026-12-04")
        self.assertEqual(target, dt.datetime(2026, 12, 4, 17, 30, tzinfo=UTC))       # 12:30 EST
        self.assertGreaterEqual(gap, 240)

        history.append({"id": "btc:lunch", "accepted_at_utc": "2026-12-04T17:31:00Z",
                        "publication_key": "peak-lunch-2026-12-04"})
        target2, gap2, key2 = pulse.next_target(history)
        self.assertEqual(key2, "peak-dinner-2026-12-04")
        self.assertEqual(target2, dt.datetime(2026, 12, 4, 23, 30, tzinfo=UTC))      # 18:30 EST
        self.assertGreaterEqual(gap2, 240)

        history.append({"id": "btc:dinner", "accepted_at_utc": "2026-12-04T23:32:00Z",
                        "publication_key": "peak-dinner-2026-12-04"})
        target3, gap3, key3 = pulse.next_target(history)
        self.assertEqual(key3, "peak-morning-2026-12-05")
        self.assertEqual(target3, dt.datetime(2026, 12, 5, 13, 0, tzinfo=UTC))       # 08:00 EST next day
        self.assertGreaterEqual(gap3, 240)

    def test_owner_publish_now_is_due_immediately_and_respects_four_hour_floor_for_next_slot(self):
        now = dt.datetime(2026, 12, 4, 14, 12, tzinfo=UTC)  # 09:12 EST
        history = [{"id": "btc:morning", "accepted_at_utc": "2026-12-04T13:02:00Z"}]
        self.assertEqual(pulse.resolve_pulse(history, now)["due"], "false")
        forced = pulse.resolve_pulse(history, now, force=True)
        self.assertEqual(forced["due"], "true")
        self.assertEqual(forced["forced"], "true")
        self.assertEqual(forced["wait_seconds"], 0)
        self.assertEqual(forced["target_utc"], now.isoformat().replace("+00:00", "Z"))
        self.assertEqual(forced["slot"], "pulse-now-20261204-1512")

        # If owner forced a post at 14:15 UTC (09:15 EST), 12:30 EST (17:30 UTC) gets pushed to 18:15 UTC (within 90m grace)
        forced_history = [{"id": "btc:forced", "accepted_at_utc": "2026-12-04T14:15:00Z"}]
        scheduled = pulse.resolve_pulse(forced_history, dt.datetime(2026, 12, 4, 15, 0, tzinfo=UTC))
        self.assertEqual(scheduled["publication_key"], "peak-lunch-2026-12-04")
        self.assertEqual(scheduled["target_utc"], "2026-12-04T18:15:00Z")

    def test_stale_unresolved_claim_does_not_freeze_next_days_us_slots(self):
        history = [{"id": "btc:last", "accepted_at_utc": "2026-12-02T13:00:00Z"}]
        claims = [{"slot": "pulse-peak-lunch-2026-12-02", "event_id": "btc:berlin_wall",
                   "status": "claimed", "claimed_at_utc": "2026-12-02T17:30:05Z"}]
        now = dt.datetime(2026, 12, 3, 12, 45, tzinfo=UTC)  # 07:45 EST on Dec 3
        first = pulse.resolve_pulse(history, now, claims=claims)
        again = pulse.resolve_pulse(history, now + dt.timedelta(seconds=45), claims=claims)
        self.assertEqual(first["due"], "true")
        self.assertEqual(first["publication_key"], "peak-morning-2026-12-03")
        self.assertEqual(first["target_utc"], "2026-12-03T13:00:00Z")
        self.assertEqual(first["target_utc"], again["target_utc"])
        self.assertNotEqual(first["slot"], claims[0]["slot"])

    def test_released_no_upload_claim_does_not_consume_us_meal_slot(self):
        history = [{"id": "btc:morning", "accepted_at_utc": "2026-12-04T13:00:00Z"}]
        claims = [{"slot": "pulse-peak-lunch-2026-12-04", "event_id": "btc:castle_bravo",
                   "status": "released_no_upload", "claimed_at_utc": "2026-12-04T17:15:00Z"}]
        now = dt.datetime(2026, 12, 4, 17, 20, tzinfo=UTC)
        result = pulse.resolve_pulse(history, now, claims=claims)
        self.assertEqual(result["due"], "true")
        self.assertEqual(result["publication_key"], "peak-lunch-2026-12-04")
        self.assertEqual(result["target_utc"], "2026-12-04T17:30:00Z")

    def test_active_claim_locks_current_slot_and_advances_to_next_meal_slot(self):
        claims = [{"slot": "pulse-peak-morning-2026-12-04", "event_id": "btc:locked",
                   "status": "claimed", "claimed_at_utc": "2026-12-04T12:50:00Z"}]
        now = dt.datetime(2026, 12, 4, 13, 5, tzinfo=UTC)
        result = pulse.resolve_pulse([], now, claims=claims)
        self.assertEqual(result["due"], "false")
        self.assertEqual(result["publication_key"], "peak-lunch-2026-12-04")
        self.assertEqual(result["target_utc"], "2026-12-04T17:30:00Z")

    def test_slot_target_is_stable_and_due_inside_build_lead(self):
        history = [{"id": "btc:morning", "accepted_at_utc": "2026-12-04T13:00:00Z"}]
        target, gap, key = pulse.next_target(history)
        self.assertEqual(key, "peak-lunch-2026-12-04")
        self.assertEqual(gap, 270)
        early = target - dt.timedelta(minutes=pulse.BUILD_LEAD_MINUTES + 1)
        self.assertEqual(pulse.resolve_pulse(history, early)["due"], "false")
        edge = target - dt.timedelta(minutes=pulse.BUILD_LEAD_MINUTES)
        result = pulse.resolve_pulse(history, edge)
        self.assertEqual(result["due"], "true")
        self.assertEqual(result["target_utc"], target.isoformat().replace("+00:00", "Z"))
        self.assertEqual(result["kind"], "peak_lunch")
        self.assertEqual(result["publication_key"], "peak-lunch-2026-12-04")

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
            {"id": "btc:east_berlin", "accepted_at_utc": "2026-12-01T13:02:00Z",
             "release_at_utc": "2026-11-30T23:30:00Z"},
        ]
        last, last_id = pulse.latest_publish(history)
        self.assertEqual(last_id, "btc:east_berlin")
        self.assertEqual(last, dt.datetime(2026, 12, 1, 13, 2, 0, tzinfo=UTC))
        target, minutes, key = pulse.next_target(history)
        self.assertEqual(key, "peak-lunch-2026-12-01")
        self.assertEqual(target, dt.datetime(2026, 12, 1, 17, 30, tzinfo=UTC))
        self.assertEqual(minutes, 268)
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
        self.assertIn("name: NAPOLEON VVS — Endless Pulse (3x daily US morning, lunch & dinner)", workflow)
        self.assertNotIn("  schedule:", workflow)
        self.assertNotIn("- cron:", workflow)
        self.assertIn("sole automatic", workflow)
        self.assertIn("external_cron:", workflow)
        self.assertIn("workflow_dispatch", workflow)
        self.assertIn("napoleon_pulse_schedule.py --claims state/napoleon_vvs_publication_claims.json", workflow)
        self.assertIn("pulse_publication_claim.py export-exclusions", workflow)
        self.assertIn('claim_exclusions="/tmp/napoleon_vvs_claimed_story_history_${GITHUB_RUN_ID}.json"', workflow)
        self.assertIn('"$claim_exclusions"', workflow)
        self.assertNotIn('--output "$work/claimed_story_history.json"', workflow)
        self.assertEqual(workflow.count("steps.pulse.outputs.due == 'true'"), 11)
        self.assertIn("Sync the durable lock with origin before claiming", workflow)
        self.assertLess(workflow.index("Sync the durable lock with origin before claiming"),
                        workflow.index("Durably claim this slot/story before any platform upload"))
        self.assertLess(workflow.index("Wait until the target minute"),
                        workflow.index("Sync the durable lock with origin before claiming"))
        self.assertIn("steps.claim.outputs.claimed == 'true'", workflow)
        self.assertIn("Durably claim this slot/story before any platform upload", workflow)
        self.assertIn("pulse_publication_claim.py claim", workflow)
        self.assertIn("pulse_publication_claim.py finalize", workflow)
        self.assertIn("if ! grep -qx 'claimed=true'", workflow)
        self.assertIn("Duplicate slot safely skipped", workflow)
        self.assertNotIn("steps.claim.outputs.claimed != 'false'", workflow)
        self.assertIn("git add state/napoleon_vvs_publication_claims.json state/napoleon_vvs_history.json", workflow)
        self.assertGreaterEqual(workflow.count("git -c rebase.autoStash=true pull --rebase origin main"), 3)
        self.assertGreaterEqual(workflow.count("git merge -m 'chore(napoleon-vvs): merge concurrent pulse state [skip ci]' origin/main"), 2)
        self.assertGreaterEqual(workflow.count("python3 pulse_state_merge.py --ref MERGE_HEAD"), 2)
        self.assertGreaterEqual(workflow.count("git rebase --abort || true"), 2)
        self.assertIn("--remote-state \"$remote_claims\"", workflow)
        self.assertIn("git show origin/main:state/napoleon_vvs_publication_claims.json", workflow)
        self.assertIn("--history state/napoleon_vvs_history.json", workflow)
        self.assertIn('state/napoleon_vvs_history_ch2.json,$claim_exclusions', workflow)
        self.assertIn("NAPOLEON_MIN_PUBLISH_INTERVAL_HOURS: ${{ inputs.publish_now == true && '0' || '4' }}", workflow)
        self.assertIn("V41_NAPOLEON_YOUTUBE_SHORTS_DAILY_CAP: '5'", workflow)
        self.assertIn("PULSE_KIND: ${{ steps.pulse.outputs.kind }}", workflow)
        self.assertIn("PULSE_PUBLICATION_KEY: ${{ steps.pulse.outputs.publication_key }}", workflow)
        self.assertIn("daily_post_count", workflow)
        self.assertIn("publish_now:", workflow)
        self.assertIn("PULSE_FORCE: ${{ inputs.publish_now }}", workflow)
        self.assertIn("inputs.external_cron", workflow)
        self.assertIn("external cron is wake-up only", workflow)
        self.assertIn("group: napoleon-vvs-pulse", workflow)
        self.assertIn("V41_NAPOLEON_TIKTOK_ONEFRAME_COVER_ENABLED: '1'", workflow)
        self.assertNotIn("*COVER*", workflow)
        self.assertFalse(OLD_WORKFLOW.exists())
        publisher = (ROOT / "v41_napoleon_story_publish.py").read_text(encoding="utf-8")
        self.assertIn('MIN_INTERVAL_ENV = "NAPOLEON_MIN_PUBLISH_INTERVAL_HOURS"', publisher)
        self.assertIn("pulse_too_soon(history", publisher)


if __name__ == "__main__":
    unittest.main()

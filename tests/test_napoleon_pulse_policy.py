"""Rolling 4–5 hour pulse — clock policy, publisher guard, workflow wiring."""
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
    def test_never_published_starts_immediately(self):
        now = dt.datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
        result = pulse.resolve_pulse([], now)
        self.assertEqual(result["due"], "true")
        self.assertEqual(result["wait_seconds"], 0)
        self.assertEqual(result["last_publish_utc"], "")
        self.assertEqual(result["target_utc"], now.isoformat().replace("+00:00", "Z"))
        self.assertTrue(result["publication_key"].startswith("rolling-"))
        self.assertEqual(result["daily_post_count"], 5)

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
        self.assertEqual(scheduled["kind"], "random")
        self.assertTrue(scheduled["publication_key"])
        self.assertGreaterEqual(scheduled["wait_seconds"], 0)

    def test_stale_unresolved_claim_recovers_with_new_quarter_hour_slot(self):
        history = [{"id": "btc:last", "accepted_at_utc": "2026-12-02T12:00:00Z"}]
        claims = [{"slot": "pulse-peak-lunch-20261202", "event_id": "btc:berlin_wall",
                   "status": "claimed", "claimed_at_utc": "2026-12-02T17:00:05Z"}]
        now = dt.datetime(2026, 12, 3, 7, 16, tzinfo=UTC)
        first = pulse.resolve_pulse(history, now, claims=claims)
        again = pulse.resolve_pulse(history, now + dt.timedelta(seconds=45), claims=claims)
        self.assertEqual(first["due"], "true")
        self.assertEqual(first["target_utc"], "2026-12-03T07:15:00Z")
        self.assertEqual(first["target_utc"], again["target_utc"])
        self.assertNotEqual(first["slot"], claims[0]["slot"])

    def test_released_no_upload_claim_does_not_delay_next_published_story(self):
        history = [{"id": "btc:checkpoint_charlie", "accepted_at_utc": "2026-12-03T08:07:34Z"}]
        claims = [{"event_id": "btc:castle_bravo", "status": "released_no_upload",
                   "claimed_at_utc": "2026-12-03T12:34:39Z"}]
        now = dt.datetime(2026, 12, 3, 12, 45, tzinfo=UTC)
        result = pulse.resolve_pulse(history, now, claims=claims)
        target = pulse.parse_utc(result["target_utc"])
        assert target is not None
        self.assertEqual(target, pulse.next_target(history)[0])

    def test_recent_unresolved_claim_sets_the_next_four_to_five_hour_target(self):
        claims = [{"event_id": "btc:locked", "status": "claimed",
                   "claimed_at_utc": "2026-12-03T07:00:00Z"}]
        now = dt.datetime(2026, 12, 3, 7, 20, tzinfo=UTC)
        result = pulse.resolve_pulse([], now, claims=claims)
        target = pulse.parse_utc(result["target_utc"])
        assert target is not None
        self.assertGreaterEqual((target - dt.datetime(2026, 12, 3, 7, 0, tzinfo=UTC)).total_seconds(), 240 * 60)
        self.assertLessEqual((target - dt.datetime(2026, 12, 3, 7, 0, tzinfo=UTC)).total_seconds(), 300 * 60)
        self.assertEqual(result["due"], "false")

    def test_rolling_target_is_stable_and_due_inside_build_lead(self):
        history = [{"id": "btc:last", "accepted_at_utc": "2026-12-02T12:00:00Z"}]
        target, interval, _ = pulse.next_target(history)
        self.assertTrue(240 <= interval <= 300)
        early = target - dt.timedelta(minutes=pulse.BUILD_LEAD_MINUTES + 1)
        self.assertEqual(pulse.resolve_pulse(history, early)["due"], "false")
        edge = target - dt.timedelta(minutes=pulse.BUILD_LEAD_MINUTES)
        result = pulse.resolve_pulse(history, edge)
        self.assertEqual(result["due"], "true")
        self.assertEqual(result["target_utc"], target.isoformat().replace("+00:00", "Z"))
        self.assertEqual(result["kind"], "random")
        self.assertTrue(result["publication_key"].startswith("rolling-"))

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
        self.assertIn("rolling randomized 4–5 hour cadence", workflow)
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
        # 11 due-gated steps: announce, python, install, generate, wait, stale-check,
        # sync, claim, publish, persist, evidence.
        self.assertEqual(workflow.count("steps.pulse.outputs.due == 'true'"), 11)
        # The claim must be appended to origin's copy, not to the stale dispatch checkout.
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
        self.assertIn("steps.claim.outputs.claimed == 'true'", workflow)
        self.assertNotIn("steps.claim.outputs.claimed != 'false'", workflow)
        self.assertIn("git add state/napoleon_vvs_publication_claims.json state/napoleon_vvs_history.json", workflow)
        # Every state write rebases, and both write paths fall back to a structural merge
        # when the same JSON file was changed by an overlapping run (2026-12-03 outage).
        # Every place that rebases must be able to recover from a JSON-level conflict,
        # so assert the safety net exists rather than pinning exact repetition counts
        # (each new push-retry would otherwise break the test for no good reason).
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

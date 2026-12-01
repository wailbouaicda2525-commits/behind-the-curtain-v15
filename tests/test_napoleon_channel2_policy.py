"""Second TikTok channel: random four-hourly clock policy, fail-closed routing and workflow wiring."""
import datetime as dt
import json
import os
import random
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import napoleon_channel2_schedule as ch2
import v41_napoleon_story_publish as story_publisher

ROOT = Path(__file__).resolve().parents[1]
UTC = dt.timezone.utc
CH2_WORKFLOW = ROOT / ".github/workflows/napoleon_vvs_channel2.yml"
VVS_WORKFLOW = ROOT / ".github/workflows/napoleon_vvs.yml"
SECOND_ID = "5f0e1c2d3b4a5c6d7e8f9a0b"


class Channel2ScheduleTests(unittest.TestCase):
    def test_six_anchors_every_four_hours_resolve_to_named_slots(self):
        probes = {
            "0 3 * * *": (dt.datetime(2026, 12, 2, 3, 0, tzinfo=UTC), "us-late", 3),
            "0 7 * * *": (dt.datetime(2026, 12, 2, 7, 0, tzinfo=UTC), "eu-morning", 7),
            "0 11 * * *": (dt.datetime(2026, 12, 2, 11, 0, tzinfo=UTC), "us-morning", 11),
            "0 15 * * *": (dt.datetime(2026, 12, 2, 15, 0, tzinfo=UTC), "us-lunch", 15),
            "0 19 * * *": (dt.datetime(2026, 12, 2, 19, 0, tzinfo=UTC), "us-afternoon", 19),
            "0 23 * * *": (dt.datetime(2026, 12, 2, 23, 0, tzinfo=UTC), "us-prime", 23),
        }
        self.assertEqual(sorted(ch2.SLOTS), sorted(probes))
        hours = sorted(slot.anchor_hour_utc for slot in ch2.SLOTS.values())
        self.assertEqual(hours, [3, 7, 11, 15, 19, 23])          # every 4 hours, 6 posts a day
        for expression, (now, slot_name, anchor_hour) in probes.items():
            for seed in range(1, 25):
                result = ch2.resolve_slot(expression, now, rng=random.Random(seed))
                anchor = dt.datetime.fromisoformat(result["anchor_utc"].replace("Z", "+00:00"))
                target = dt.datetime.fromisoformat(result["target_utc"].replace("Z", "+00:00"))
                self.assertEqual(result["slot"], slot_name)
                self.assertEqual(anchor.hour, anchor_hour)
                self.assertTrue(result["run"])
                jitter = (target - anchor).total_seconds() / 60
                self.assertGreaterEqual(jitter, ch2.SLOTS[expression].jitter[0])
                self.assertLessEqual(jitter, ch2.SLOTS[expression].jitter[1])
                # the publish minute lands in the US evening prime window for the 23:00 anchor
                if anchor_hour == 23:
                    self.assertIn(result["target_eastern"][11:13], {"19", "20"})
                # every window, edge to edge, stays >= 30 min away from channel 1's fixed VVS slots
                lo = anchor + dt.timedelta(minutes=ch2.SLOTS[expression].jitter[0])
                hi = anchor + dt.timedelta(minutes=ch2.SLOTS[expression].jitter[1])
                for edge in (lo, hi, target):
                    for hour, minute in ch2.PRIMARY_FIXED_SLOTS_UTC:
                        distance = abs((edge.hour * 60 + edge.minute) - (hour * 60 + minute))
                        distance = min(distance, 1440 - distance)
                        self.assertGreaterEqual(distance, ch2.MIN_DISTANCE_TO_PRIMARY_MINUTES,
                                                f"{expression} -> {edge:%H:%M} too close to {hour:02d}:{minute:02d}")

    def test_random_minute_never_repeats_a_recent_publication_minute(self):
        now = dt.datetime(2026, 12, 2, 19, 0, tzinfo=UTC)
        first = ch2.resolve_slot("0 19 * * *", now, rng=random.Random(42))
        collision = first["utc_minute"]
        history = [{"accepted_at_utc": f"2026-12-01T{collision}:00+00:00"}]
        second = ch2.resolve_slot("0 19 * * *", now, history=history, rng=random.Random(42))
        self.assertNotEqual(second["utc_minute"], collision)
        self.assertEqual(second["slot"], first["slot"])

    def test_manual_dispatch_without_cron_takes_the_next_anchor(self):
        now = dt.datetime(2026, 12, 2, 9, 30, tzinfo=UTC)          # between the 07:00 and 11:00 anchors
        self.assertEqual(ch2.next_anchor_expression(now), "0 11 * * *")
        result = ch2.resolve_slot("", now, rng=random.Random(5))
        self.assertEqual(result["slot"], "us-morning")
        anchor = dt.datetime.fromisoformat(result["anchor_utc"].replace("Z", "+00:00"))
        self.assertGreater(anchor, now)
        self.assertEqual(ch2.next_anchor_expression(dt.datetime(2026, 12, 2, 11, 0, tzinfo=UTC)), "0 15 * * *")

    def test_unknown_expression_and_dates_before_go_live(self):
        with self.assertRaises(ValueError):
            ch2.resolve_slot("15 16 * * *", dt.datetime(2026, 12, 2, tzinfo=UTC))
        early = ch2.resolve_slot("0 3 * * *", dt.datetime(2026, 11, 20, 3, 0, tzinfo=UTC), rng=random.Random(1))
        self.assertFalse(early["run"])

    def test_recent_minutes_reads_the_latest_twelve_only(self):
        rows = [{"accepted_at_utc": f"2026-12-01T{hour:02d}:{minute:02d}:00+00:00"}
                for hour in range(0, 13) for minute in (5, 35)]
        self.assertEqual(len(ch2.recent_minutes(rows)), ch2.RECENT_MINUTES_REMEMBERED)


class Channel2RoutingTests(unittest.TestCase):
    def test_switch_requires_enabled_and_token(self):
        base = {ch2_env: "" for ch2_env in (story_publisher.CHANNEL2_ENABLED_ENV, story_publisher.CHANNEL2_APPROVAL_TOKEN_ENV)}
        with mock.patch.dict(os.environ, {**base, story_publisher.CHANNEL2_ENABLED_ENV: "1"}, clear=False):
            self.assertFalse(story_publisher.channel2_authorized())
        with mock.patch.dict(os.environ, {**base, story_publisher.CHANNEL2_ENABLED_ENV: "1",
                                          story_publisher.CHANNEL2_APPROVAL_TOKEN_ENV: story_publisher.CHANNEL2_APPROVAL}, clear=False):
            self.assertTrue(story_publisher.channel2_authorized())

    def _env(self, channel_id: str) -> dict:
        return {
            story_publisher.CHANNEL2_ENABLED_ENV: "1",
            story_publisher.CHANNEL2_APPROVAL_TOKEN_ENV: story_publisher.CHANNEL2_APPROVAL,
            story_publisher.CHANNEL2_ID_ENV: channel_id,
        }

    def test_secondary_channel_fails_closed(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            for key in (story_publisher.CHANNEL2_ENABLED_ENV, story_publisher.CHANNEL2_APPROVAL_TOKEN_ENV,
                        story_publisher.CHANNEL2_ID_ENV):
                os.environ.pop(key, None)
            with self.assertRaisesRegex(RuntimeError, "approval"):
                story_publisher.resolve_tiktok_channel("secondary")
        with (
            mock.patch.dict(os.environ, {k: v for k, v in self._env(SECOND_ID).items()
                                         if k != story_publisher.CHANNEL2_ID_ENV}, clear=False),
            self.assertRaisesRegex(RuntimeError, "BUFFER_BTC_TIKTOK_CHANNEL_2_ID"),
        ):
            story_publisher.resolve_tiktok_channel("secondary")
        with (
            mock.patch.dict(os.environ, self._env("6b09cf518541f09ecbc5d3b2"), clear=False),
            self.assertRaisesRegex(RuntimeError, "exclusion list"),
        ):
            story_publisher.resolve_tiktok_channel("secondary")
        with (
            mock.patch.dict(os.environ, self._env("primary-1"), clear=False),
            mock.patch.object(story_publisher, "find_btc_tiktok_channel", return_value=("primary-1", "BTC")),
            self.assertRaisesRegex(RuntimeError, "different channel"),
        ):
            story_publisher.resolve_tiktok_channel("secondary")
        with self.assertRaisesRegex(RuntimeError, "Unknown TikTok channel"):
            story_publisher.resolve_tiktok_channel("third")

    def _buffer_channels(self, channels):
        def fake_gql(query, variables=None):
            if "organizations" in query and "channels" not in query:
                return {"account": {"organizations": [{"id": "org-1", "name": "BTC"}]}}
            return {"channels": channels}
        return fake_gql

    def test_secondary_channel_is_verified_against_buffer(self):
        channels = [
            {"id": "primary-1", "name": "behind.thecurtain", "displayName": "Behind The Curtain", "service": "tiktok"},
            {"id": SECOND_ID, "name": "btc.archive", "displayName": "Behind The Curtain Archive", "service": "tiktok"},
            {"id": "fb-1", "name": "page", "displayName": "BTC Page", "service": "facebook"},
        ]
        with (
            mock.patch.dict(os.environ, self._env(SECOND_ID), clear=False),
            mock.patch.object(story_publisher, "find_btc_tiktok_channel", return_value=("primary-1", "BTC")),
            mock.patch.object(story_publisher, "_buffer_gql", side_effect=self._buffer_channels(channels)),
        ):
            self.assertEqual(story_publisher.resolve_tiktok_channel("secondary"),
                             (SECOND_ID, "Behind The Curtain Archive"))
            self.assertEqual(story_publisher.resolve_tiktok_channel("primary"), ("primary-1", "BTC"))
        with (
            mock.patch.dict(os.environ, self._env(SECOND_ID), clear=False),
            mock.patch.object(story_publisher, "find_btc_tiktok_channel", return_value=("primary-1", "BTC")),
            mock.patch.object(story_publisher, "_buffer_gql", side_effect=self._buffer_channels([channels[0]])),
            self.assertRaisesRegex(RuntimeError, "was not found in Buffer"),
        ):
            story_publisher.resolve_tiktok_channel("secondary")
        with (
            mock.patch.dict(os.environ, self._env("fb-1"), clear=False),
            mock.patch.object(story_publisher, "find_btc_tiktok_channel", return_value=("primary-1", "BTC")),
            mock.patch.object(story_publisher, "_buffer_gql", side_effect=self._buffer_channels(channels)),
            self.assertRaisesRegex(RuntimeError, "not a connected TikTok channel|was not found in Buffer"),
        ):
            story_publisher.resolve_tiktok_channel("secondary")

    def test_secondary_channel_can_be_given_by_handle_but_never_the_primary_handle(self):
        channels = [
            {"id": "primary-1", "name": "behind.the.curtai840", "displayName": "Behind The Curtain", "service": "tiktok"},
            {"id": SECOND_ID, "name": "btc.archive2", "displayName": "@BTC Archive 2", "service": "tiktok"},
            {"id": "old-1", "name": "btc.archive2", "displayName": "disconnected dupe", "service": "tiktok", "isDisconnected": True},
        ]
        env = {story_publisher.CHANNEL2_ENABLED_ENV: "1",
               story_publisher.CHANNEL2_APPROVAL_TOKEN_ENV: story_publisher.CHANNEL2_APPROVAL,
               story_publisher.CHANNEL2_NAME_ENV: "@BTC Archive 2"}
        with (
            mock.patch.dict(os.environ, env, clear=False),
            mock.patch.object(story_publisher, "find_btc_tiktok_channel", return_value=("primary-1", "BTC")),
            mock.patch.object(story_publisher, "_buffer_gql", side_effect=self._buffer_channels(channels)),
        ):
            os.environ.pop(story_publisher.CHANNEL2_ID_ENV, None)
            self.assertEqual(story_publisher.resolve_tiktok_channel("secondary"), (SECOND_ID, "@BTC Archive 2"))
        # the handle the owner sent is channel 1 -> refused with an explicit message
        with (
            mock.patch.dict(os.environ, {**env, story_publisher.CHANNEL2_NAME_ENV: "behind.the.curtai840"}, clear=False),
            mock.patch.object(story_publisher, "find_btc_tiktok_channel", return_value=("primary-1", "BTC")),
            mock.patch.object(story_publisher, "_buffer_gql", side_effect=self._buffer_channels(channels)),
            self.assertRaisesRegex(RuntimeError, "PRIMARY"),
        ):
            story_publisher.resolve_tiktok_channel("secondary")
        with (
            mock.patch.dict(os.environ, {**env, story_publisher.CHANNEL2_NAME_ENV: "does.not.exist"}, clear=False),
            mock.patch.object(story_publisher, "find_btc_tiktok_channel", return_value=("primary-1", "BTC")),
            mock.patch.object(story_publisher, "_buffer_gql", side_effect=self._buffer_channels(channels)),
            self.assertRaisesRegex(RuntimeError, "No connected TikTok channel named"),
        ):
            story_publisher.resolve_tiktok_channel("secondary")
        ambiguous = channels + [{"id": "dup-1", "name": "btc.archive2", "displayName": "BTC Archive 2", "service": "tiktok"}]
        with (
            mock.patch.dict(os.environ, env, clear=False),
            mock.patch.object(story_publisher, "find_btc_tiktok_channel", return_value=("primary-1", "BTC")),
            mock.patch.object(story_publisher, "_buffer_gql", side_effect=self._buffer_channels(ambiguous)),
            self.assertRaisesRegex(RuntimeError, "Several TikTok channels"),
        ):
            story_publisher.resolve_tiktok_channel("secondary")

    def _plan(self, root: Path) -> dict:
        video = root / "story.mp4"
        video.write_bytes(b"0" * 64)
        plan = {"created": True, "item": {
            "asset_local_path": str(video), "title": "The Glomar Explorer?", "caption": "caption",
            "content_id": "napoleon-vvs-story-btc-project-azorian-20261202",
            "history_entry": {"id": "btc:project_azorian", "title": "The Glomar Explorer?"},
            "qa": {"story_topic": "Project Azorian", "production_system": "NAPOLEON VVS",
                   "source_manifest": str(root / "SOURCE_MANIFEST.json")},
        }}
        (root / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
        return plan

    def test_publish_story_secondary_is_tiktok_only_on_channel_2_with_oneframe_cover(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._plan(root)
            baked = root / "tiktok_oneframe" / "story-tiktok-oneframe.mp4"
            baked.parent.mkdir(parents=True, exist_ok=True)
            baked.write_bytes(b"1" * 64)
            report = {"cover_frames": 1, "cover": {"name": "PROJECT AZORIAN", "cover_sha256": "abc"},
                      "verification": {"verified": True, "tiktok_asset_sha256": "def", "audio_identical": True}}
            env = {
                **self._env(SECOND_ID),
                "V41_NAPOLEON_TIKTOK_ONEFRAME_COVER_ENABLED": "1",
                "V41_NAPOLEON_TIKTOK_ONEFRAME_COVER_APPROVAL_TOKEN": story_publisher.ONEFRAME_APPROVAL,
                "SOCIAL_SLOT": "us-prime", "NAPOLEON_VVS_LOCAL_DATE": "2026-12-02",
            }
            with (
                mock.patch.dict(os.environ, env, clear=False),
                mock.patch.object(story_publisher, "assert_authorized"),
                mock.patch.object(story_publisher, "validate_plan",
                                  return_value=(json.loads((root / "plan.json").read_text())["item"], root / "story.mp4",
                                  {"duration_seconds": 58.0, "width": 1080, "height": 1920, "fps": 30.0, "frames": 1740})),
                mock.patch.object(story_publisher, "find_btc_tiktok_channel", return_value=("primary-1", "BTC")),
                mock.patch.object(story_publisher, "_buffer_gql", side_effect=self._buffer_channels([
                    {"id": SECOND_ID, "name": "btc2", "displayName": "Behind The Curtain 2", "service": "tiktok"}])),
                mock.patch.object(story_publisher, "prepare_tiktok_oneframe_asset", return_value=(baked, report)),
                mock.patch.object(story_publisher, "publish_to_buffer",
                                  return_value={"post_id": "post-2", "status": "sending", "due_at": "x", "public_asset_url": "u"}) as publish,
                mock.patch.object(story_publisher, "_wait_buffer_sent",
                                  return_value={"status": "sent", "externalLink": "https://tiktok.com/@btc2/video/2"}),
                mock.patch.object(story_publisher, "fb_is_configured", return_value=True),
                mock.patch.object(story_publisher, "upload_fb_reel") as fb,
            ):
                self.assertEqual(story_publisher.publish_story(
                    root / "plan.json", story_publisher.CONFIRM, True,
                    root / "history_ch2.json", root / "receipt_ch2.json", tiktok_channel="secondary"), 0)
            fb.assert_not_called()
            self.assertEqual(publish.call_args.args[0], SECOND_ID)
            self.assertEqual(publish.call_args.args[1], str(baked))
            self.assertEqual(publish.call_args.kwargs["thumbnail_offset_ms"], 0)
            receipt = json.loads((root / "receipt_ch2.json").read_text(encoding="utf-8"))
            self.assertEqual(receipt["platforms"], ["tiktok"])
            self.assertEqual(receipt["tiktok_channel"], "secondary")
            self.assertEqual(receipt["tiktok_channel_id"], SECOND_ID)
            self.assertEqual(receipt["channel"], "Behind The Curtain 2")
            self.assertEqual(receipt["facebook_status"], "skipped_second_tiktok_channel")
            self.assertIsNone(receipt["facebook_reel_id"])
            self.assertTrue(receipt["tiktok_oneframe_cover"])
            self.assertEqual(receipt["tiktok_cover"]["name"], "PROJECT AZORIAN")
            row = json.loads((root / "history_ch2.json").read_text(encoding="utf-8"))[-1]
            self.assertEqual(row["tiktok_channel"], "secondary")
            self.assertEqual(row["platforms"], ["tiktok"])


class Channel2WorkflowPolicyTests(unittest.TestCase):
    def test_channel2_workflow_is_tiktok_only_random_and_never_duplicates_channel_1(self):
        workflow = CH2_WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("name: NAPOLEON VVS — Second TikTok Channel", workflow)
        self.assertEqual(workflow.count("- cron:"), 6)
        for cron in ch2.SLOTS:
            self.assertIn(f"cron: '{cron}'", workflow)
        self.assertIn("napoleon_channel2_schedule.py", workflow)
        self.assertIn("--tiktok-channel secondary", workflow)
        self.assertIn("--history state/napoleon_vvs_history_ch2.json", workflow)
        self.assertIn("--exclude-history state/napoleon_vvs_history.json", workflow)
        self.assertIn("BUFFER_BTC_TIKTOK_CHANNEL_2_ID: ${{ secrets.BUFFER_BTC_TIKTOK_CHANNEL_2_ID }}", workflow)
        self.assertIn("BUFFER_BTC_TIKTOK_CHANNEL_2_NAME: ${{ secrets.BUFFER_BTC_TIKTOK_CHANNEL_2_NAME }}", workflow)
        self.assertIn("@behind.the.curtai840", workflow)   # channel 1 handle spelled out in the skip notice
        self.assertIn("V41_NAPOLEON_TIKTOK_CHANNEL2_ENABLED: '1'", workflow)
        self.assertIn("V41_NAPOLEON_TIKTOK_CHANNEL2_APPROVAL_TOKEN: 'OWNER-APPROVED-SECOND-TIKTOK-CHANNEL-2026-12-01'", workflow)
        self.assertIn("V41_NAPOLEON_TIKTOK_ONEFRAME_COVER_ENABLED: '1'", workflow)
        self.assertNotIn("FB_PAGE_ID", workflow)
        self.assertNotIn("upload_fb_reel", workflow)
        self.assertNotIn("*COVER*", workflow)
        # nothing is generated or published until the second channel id secret exists
        self.assertIn("id: channel", workflow)
        self.assertIn("BUFFER_BTC_TIKTOK_CHANNEL_2_ID: ${{ secrets.BUFFER_BTC_TIKTOK_CHANNEL_2_ID }}", workflow)
        self.assertIn("BUFFER_BTC_TIKTOK_CHANNEL_2_NAME: ${{ secrets.BUFFER_BTC_TIKTOK_CHANNEL_2_NAME }}", workflow)
        self.assertIn("@behind.the.curtai840", workflow)   # channel 1 handle spelled out in the skip notice
        self.assertEqual(workflow.count("steps.channel.outputs.configured == 'true'"), 9)
        self.assertIn('CHANNEL2_NAME: ${{ secrets.BUFFER_BTC_TIKTOK_CHANNEL_2_NAME }}', workflow)
        self.assertIn("workflow_dispatch", workflow)
        # the primary channel never reuses a channel-2 story either
        vvs = VVS_WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("--exclude-history state/napoleon_vvs_history_ch2.json", vvs)
        self.assertEqual(vvs.count("- cron:"), 4)
        generator = (ROOT / "v41_napoleon_short_generator.py").read_text(encoding="utf-8")
        self.assertIn("--exclude-history", generator)
        self.assertIn("excluded_ids=rejected_no_video | other_channel_ids", generator)
        publisher = (ROOT / "v41_napoleon_story_publish.py").read_text(encoding="utf-8")
        self.assertIn('CHANNEL2_APPROVAL = "OWNER-APPROVED-SECOND-TIKTOK-CHANNEL-2026-12-01"', publisher)
        self.assertIn('"skipped_second_tiktok_channel"', publisher)
        self.assertIn("ONE-FRAME COVER NOT APPLIED", publisher)   # cover failure never loses the slot


if __name__ == "__main__":
    unittest.main()

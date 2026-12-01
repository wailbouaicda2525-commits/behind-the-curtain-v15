import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import napoleon_vvs_schedule
import scout_v15
import tiktok_buffer_v21
import v41_napoleon_story_publish
from v41_napoleon_short_generator import archival_clip_matches_event


ROOT = Path(__file__).resolve().parents[1]


class NapoleonStoryPolicyTests(unittest.TestCase):
    def test_curated_story_pool_excludes_person_profiles(self):
        eligible = [row[0] for row in scout_v15.BTC_SECRET_CATALOG if row[0] not in scout_v15.PERSON_LED_BTC_TOPICS]
        self.assertGreaterEqual(len(eligible), 100)
        self.assertTrue(scout_v15.PERSON_LED_BTC_TOPICS.isdisjoint(eligible))
        self.assertIn("Project Azorian", eligible)
        self.assertIn("June 1962 Alcatraz escape", eligible)
        self.assertNotIn("D. B. Cooper", eligible)
        self.assertNotIn("Aldrich Ames", eligible)

    def test_story_scout_advances_to_a_different_unused_event(self):
        with tempfile.TemporaryDirectory() as tmp:
            history = Path(tmp) / "history.json"
            history.write_text(json.dumps([{"id": "btc:project_azorian"}]), encoding="utf-8")

            def fake_dossier(item, *_args, **_kwargs):
                return {
                    "id": f"btc:{item[0].lower().replace(' ', '_')}",
                    "topic": item[0],
                    "images": ["one", "two", "three"],
                    "image_sources": [
                        {"source_url": "https://example.com/1"},
                        {"source_url": "https://example.com/2"},
                        {"source_url": "https://example.com/3"},
                    ],
                }

            with mock.patch.object(scout_v15, "_build_catalog_dossier", side_effect=fake_dossier):
                event = scout_v15.scout_story_event(history_path=str(history), work_dir=tmp)
            self.assertEqual(event["story_topic"], "Operation Gold")
            self.assertIs(event["story_first"], True)
            self.assertIs(event["person_led"], False)

    def test_story_scout_rejects_person_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(RuntimeError, "Person-led BTC profiles are disabled"):
                scout_v15.scout_story_event(
                    history_path=str(Path(tmp) / "history.json"),
                    work_dir=tmp,
                    topic_override="D. B. Cooper",
                )

    def test_tiktok_story_request_omits_thumbnail_metadata(self):
        captured = {}

        def fake_gql(_query, variables=None):
            captured.update(variables or {})
            return {"createPost": {"post": {"id": "post-1", "status": "sending"}}}

        with (
            mock.patch.object(tiktok_buffer_v21, "assert_publish_unlocked"),
            mock.patch.object(tiktok_buffer_v21, "upload_mp4_to_release", return_value="https://example.com/story.mp4"),
            mock.patch.object(tiktok_buffer_v21, "_buffer_gql", side_effect=fake_gql),
        ):
            tiktok_buffer_v21.publish_to_buffer(
                "channel-1", "story.mp4", "caption", delay_minutes=0,
                publish_now=True, thumbnail_offset_ms=None,
            )
        video = captured["input"]["assets"][0]["video"]
        self.assertNotIn("metadata", video)

    def test_unrelated_embedded_archive_video_is_rejected(self):
        event = {
            "story_topic": "East Berlin",
            "hook_hint": "What daily life was like behind the Berlin Wall",
            "location": "East Berlin, Germany",
        }
        self.assertFalse(archival_clip_matches_event(
            {"tag": "Swigarts Mill.webm", "source_url": "https://commons.wikimedia.org/Swigarts_Mill.webm"},
            event,
        ))
        self.assertTrue(archival_clip_matches_event(
            {"tag": "Berlin Documentary.webm", "source_url": "https://commons.wikimedia.org/Berlin_Documentary.webm"},
            event,
        ))

    def test_story_plan_accepts_no_miniature_and_two_platforms_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            video = root / "story.mp4"
            video.write_bytes(b"test")
            manifest = root / "SOURCE_MANIFEST.json"
            manifest.write_text(json.dumps({
                "format": "story",
                "person_led": False,
                "custom_miniature": False,
                "ai_generated_visuals": False,
                "fact_sources": ["https://example.com/fact"],
                "archival_images": [
                    {"source_url": "https://example.com/1"},
                    {"source_url": "https://example.com/2"},
                    {"source_url": "https://example.com/3"},
                ],
                "archival_videos": [{
                    "source_url": "https://archive.example.com/film.mp4",
                    "exact_story": True,
                    "is_archival": True,
                }],
            }), encoding="utf-8")
            plan = {"created": True, "item": {
                "asset_local_path": str(video),
                "qa": {
                    "auto_qa_passed": True,
                    "story_only": True,
                    "character_only": False,
                    "person_led": False,
                    "source_only_visuals": True,
                    "ai_generated_visuals": False,
                    "custom_miniature": False,
                    "platforms": ["tiktok", "facebook_reels"],
                    "source_manifest": str(manifest),
                    "exact_archival_video_count": 1,
                    "moving_archive_seconds": 8.5,
                },
            }}
            capture = mock.Mock()
            capture.get.side_effect = [30.0, 2160, 1080, 1920]
            with mock.patch.object(v41_napoleon_story_publish.cv2, "VideoCapture", return_value=capture):
                _item, _video, media = v41_napoleon_story_publish.validate_plan(plan)
            self.assertEqual(media["duration_seconds"], 72.0)

            photo_only = json.loads(manifest.read_text(encoding="utf-8"))
            photo_only["archival_videos"] = []
            manifest.write_text(json.dumps(photo_only), encoding="utf-8")
            capture2 = mock.Mock()
            capture2.get.side_effect = [30.0, 2160, 1080, 1920]
            with (
                mock.patch.object(v41_napoleon_story_publish.cv2, "VideoCapture", return_value=capture2),
                self.assertRaisesRegex(RuntimeError, "moving archival footage"),
            ):
                v41_napoleon_story_publish.validate_plan(plan)

    def test_napoleon_vvs_runtime_and_final_workflow_policy(self):
        workflow_path = ROOT / ".github/workflows/napoleon_vvs.yml"
        legacy_workflow = ROOT / ".github/workflows/social_autopilot.yml"
        generator = (ROOT / "v41_napoleon_short_generator.py").read_text(encoding="utf-8")
        story_publisher = (ROOT / "v41_napoleon_story_publish.py").read_text(encoding="utf-8")

        # Runtime can be pushed before the workflow-scope OAuth permission is
        # granted. Once the final workflow lands, the obsolete scheduler must
        # disappear and the full four-slot policy is checked here.
        if workflow_path.exists():
            workflow = workflow_path.read_text(encoding="utf-8")
            self.assertFalse(legacy_workflow.exists())
            self.assertIn("name: NAPOLEON VVS", workflow)
            self.assertEqual(workflow.count("- cron:"), 4)
            for cron in ("15 16 * * *", "15 18 * * *", "15 22 * * *", "15 0 * * *"):
                self.assertIn(cron, workflow)
            self.assertIn("--story", workflow)
            self.assertIn("--history state/napoleon_vvs_history.json", workflow)
            self.assertIn("NAPOLEON_VVS_TARGET_UTC", workflow)
            self.assertIn("v41_napoleon_story_publish.py", workflow)
            self.assertNotIn("SOCIAL_CROSSPOST_YOUTUBE", workflow)
            self.assertNotIn("upload_video_to_youtube", workflow)
            self.assertNotIn("REQUIRE_YOUTUBE_MINIATURE", workflow)
            self.assertNotIn("*COVER*", workflow)
        else:
            self.assertTrue(legacy_workflow.exists())

        self.assertIn('PRODUCTION_SYSTEM = "NAPOLEON VVS"', generator)
        self.assertIn('PRODUCTION_SYSTEM = "NAPOLEON VVS"', story_publisher)
        self.assertNotIn("upload_video_to_youtube", story_publisher)
        self.assertIn("thumb_path=None", story_publisher)
        # TikTok one-frame clean cover (owner, 2026-12-01): frame 0 only, thumbnailOffset = 0 ms,
        # Facebook keeps the untouched master; the story itself still has no cover card.
        self.assertIn('ONEFRAME_APPROVAL = "OWNER-APPROVED-TIKTOK-ONEFRAME-CLEAN-COVER-2026-12-01"', story_publisher)
        self.assertIn("ONEFRAME_THUMBNAIL_OFFSET_MS", story_publisher)
        self.assertIn("prepare_tiktok_oneframe_asset", story_publisher)
        self.assertIn("V41_NAPOLEON_TIKTOK_ONEFRAME_COVER_ENABLED: '1'", workflow)
        self.assertIn("V41_NAPOLEON_TIKTOK_ONEFRAME_COVER_APPROVAL_TOKEN: 'OWNER-APPROVED-TIKTOK-ONEFRAME-CLEAN-COVER-2026-12-01'", workflow)
        self.assertIn("/tmp/napoleon_vvs_*/tiktok_oneframe/*", workflow)

    def test_napoleon_vvs_slots_are_four_per_algiers_day_from_tomorrow(self):
        probes = {
            "15 16 * * *": (dt.datetime(2026, 11, 25, 16, 15, tzinfo=dt.timezone.utc), "eu-1830", "18:30"),
            "15 18 * * *": (dt.datetime(2026, 11, 25, 18, 15, tzinfo=dt.timezone.utc), "eu-2030", "20:30"),
            "15 22 * * *": (dt.datetime(2026, 11, 24, 22, 15, tzinfo=dt.timezone.utc), "us-0030", "00:30"),
            "15 0 * * *": (dt.datetime(2026, 11, 25, 0, 15, tzinfo=dt.timezone.utc), "us-0230", "02:30"),
        }
        local_dates = []
        for expression, (now, slot, local_time) in probes.items():
            result = napoleon_vvs_schedule.resolve_slot(expression, now)
            self.assertTrue(result["run"])
            self.assertEqual(result["slot"], slot)
            self.assertEqual(result["local_time"], local_time)
            local_dates.append(result["local_date"])
        self.assertEqual(local_dates, ["2026-11-25"] * 4)


if __name__ == "__main__":
    unittest.main()

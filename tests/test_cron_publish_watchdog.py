import datetime as dt
from pathlib import Path

from cron_publish_watchdog import GRACE_MINUTES, inspect
from napoleon_pulse_schedule import UTC, next_target


def test_watchdog_runs_on_pulse_completion_as_well_as_schedule():
    workflow = (Path(__file__).resolve().parents[1] / ".github/workflows/btc_publish_cron_watchdog.yml").read_text()
    assert "workflow_run:" in workflow
    assert "types: [completed]" in workflow
    assert "NAPOLEON VVS — Endless Pulse (3x daily US morning, lunch & dinner)" in workflow


def test_watchdog_only_alerts_after_due_time_plus_grace():
    last = dt.datetime(2026, 12, 1, 17, 16, tzinfo=UTC)  # 12:16 EST (lunch)
    history = [{"id": "btc:test", "accepted_at_utc": last.isoformat()}]
    target, _interval, key = next_target(history)
    assert key == "peak-dinner-2026-12-01"
    assert target == dt.datetime(2026, 12, 1, 23, 30, tzinfo=UTC)
    before = inspect(history, target + dt.timedelta(minutes=GRACE_MINUTES - 1))
    overdue = inspect(history, target + dt.timedelta(minutes=GRACE_MINUTES))
    assert before["overdue"] is False
    assert overdue["overdue"] is True
    assert overdue["alert"] is True
    assert overdue["target_utc"] == target.isoformat().replace("+00:00", "Z")


def test_newly_confirmed_post_resets_alarm():
    now = dt.datetime(2026, 12, 2, 12, tzinfo=UTC)
    history = [{"id": "btc:latest", "accepted_at_utc": now.isoformat()}]
    assert inspect(history, now + dt.timedelta(minutes=30))["overdue"] is False


def test_no_publication_does_not_invent_a_deadline():
    result = inspect([], dt.datetime(2026, 12, 2, tzinfo=UTC))
    assert result["alert"] is False
    assert result["target_utc"] == ""


def test_missing_platform_success_is_alerted_immediately():
    history = [{"id": "btc:partial", "accepted_at_utc": "2026-12-02T08:00:00Z",
                "platforms": ["tiktok", "facebook_reels", "youtube_shorts"],
                "tiktok_status": "sent", "facebook_status": "published", "youtube_status": "failed"}]
    result = inspect(history, dt.datetime(2026, 12, 2, 8, 5, tzinfo=UTC))
    assert result["alert"] is True
    assert result["platform_issue"] is True
    assert "youtube_shorts=failed" in result["platform_failures"]


def test_partial_owner_directed_run_only_checks_expected_platforms():
    history = [{"id": "btc:fb_yt_only", "accepted_at_utc": "2026-12-02T08:00:00Z",
                "platforms": ["facebook_reels", "youtube_shorts"],
                "facebook_status": "published", "youtube_status": "published", "tiktok_status": "skipped_by_owner"}]
    result = inspect(history, dt.datetime(2026, 12, 2, 8, 5, tzinfo=UTC))
    assert result["alert"] is False


def test_latest_failed_pulse_is_alerted_but_in_progress_run_is_not():
    history = [{"id": "btc:all_good", "accepted_at_utc": "2026-12-02T08:00:00Z",
                "platforms": ["tiktok", "facebook_reels", "youtube_shorts"],
                "tiktok_status": "sent", "facebook_status": "published", "youtube_status": "published"}]
    failed = inspect(history, dt.datetime(2026, 12, 2, 8, 5, tzinfo=UTC),
                     {"databaseId": 123, "status": "completed", "conclusion": "failure", "url": "run"})
    running = inspect(history, dt.datetime(2026, 12, 2, 8, 5, tzinfo=UTC),
                      {"databaseId": 124, "status": "in_progress", "conclusion": "", "url": "run"})
    assert failed["alert"] is True and failed["pulse_run_issue"] is True
    assert running["alert"] is False and running["pulse_run_issue"] is False


def test_watchdog_handles_gh_run_list_array_and_ambiguous_claims():
    workflow = (Path(__file__).resolve().parents[1] / ".github/workflows/btc_publish_cron_watchdog.yml").read_text()
    assert "--jq '.[0] // {}'" in workflow
    assert 'LATEST_PULSE_RUN="$latest" python3 cron_publish_watchdog.py' in workflow

    history = [{"id": "btc:ok", "accepted_at_utc": "2026-12-02T08:00:00Z",
                "platforms": ["tiktok", "facebook_reels"],
                "tiktok_status": "sent", "facebook_status": "published"}]
    as_list = inspect(history, dt.datetime(2026, 12, 2, 8, 5, tzinfo=UTC),
                      [{"databaseId": 999, "status": "completed", "conclusion": "failure", "url": "u"}])
    assert as_list["alert"] is True and as_list["pulse_run_issue"] is True

    ambiguous = inspect(history, dt.datetime(2026, 12, 2, 8, 5, tzinfo=UTC),
                        claims=[{"slot": "pulse-1", "event_id": "btc:partial", "status": "ambiguous"}])
    assert ambiguous["alert"] is True
    assert ambiguous["ambiguous_lock_count"] == 1
    assert "btc:partial" in ambiguous["alert_reason"]

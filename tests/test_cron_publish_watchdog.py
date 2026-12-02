import datetime as dt

from cron_publish_watchdog import GRACE_MINUTES, inspect
from napoleon_pulse_schedule import UTC, interval_minutes


def test_watchdog_only_alerts_after_due_time_plus_grace():
    last = dt.datetime(2026, 12, 1, 17, 16, tzinfo=UTC)
    history = [{"id": "btc:test", "accepted_at_utc": last.isoformat()}]
    interval = interval_minutes("btc:test|" + last.isoformat())
    target = last + dt.timedelta(minutes=interval)
    before = inspect(history, target + dt.timedelta(minutes=GRACE_MINUTES - 1))
    overdue = inspect(history, target + dt.timedelta(minutes=GRACE_MINUTES))
    assert before["overdue"] is False
    assert overdue["overdue"] is True
    assert overdue["target_utc"] == target.isoformat().replace("+00:00", "Z")


def test_newly_confirmed_post_resets_alarm():
    now = dt.datetime(2026, 12, 2, 12, tzinfo=UTC)
    history = [{"id": "btc:latest", "accepted_at_utc": now.isoformat()}]
    assert inspect(history, now + dt.timedelta(minutes=30))["overdue"] is False


def test_no_publication_does_not_invent_a_deadline():
    result = inspect([], dt.datetime(2026, 12, 2, tzinfo=UTC))
    assert result["overdue"] is False
    assert result["target_utc"] == ""

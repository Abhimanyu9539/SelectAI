"""Refresh schedules: when one runs next, and which ones are refused. 2026-12-14 is a Monday."""

from datetime import UTC, datetime

import pytest

from selectai.dashboards.schedule import next_run, validate_schedule

NOT_VALID = "That schedule isn't valid."
TOO_OFTEN = "Pick a schedule that runs at most once an hour."


def utc(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


@pytest.mark.parametrize(
    "cron, after, tz, expected",
    [
        ("0 8 * * *", "2026-12-14 07:59", "UTC", "2026-12-14 08:00"),
        ("0 8 * * *", "2026-12-14 08:00", "UTC", "2026-12-15 08:00"),
        # 08:00 in India is 02:30 UTC, so it has already passed that day.
        ("0 8 * * *", "2026-12-14 03:00", "Asia/Kolkata", "2026-12-15 02:30"),
        ("0 * * * *", "2026-12-14 10:15", "UTC", "2026-12-14 11:00"),
        # Friday rolls over to Monday.
        ("30 7 * * 1-5", "2026-12-18 08:00", "UTC", "2026-12-21 07:30"),
        # New York's clocks go forward on 8 March 2026: 08:00 stays 08:00 there and moves in UTC.
        ("0 8 * * *", "2026-03-07 14:00", "America/New_York", "2026-03-08 12:00"),
    ],
)
def test_the_next_run_after_a_moment(cron, after, tz, expected):
    run = next_run(cron, utc(after), tz)

    assert (run, run.tzinfo) == (utc(expected), UTC)


@pytest.mark.parametrize("cron", ["0 8 * * *", "0 * * * *", "59 23 1 * *", "30 7 * * 1-5", "0 8,16 * * mon"])
def test_a_schedule_that_runs_at_most_hourly_is_accepted(cron):
    validate_schedule(cron)


@pytest.mark.parametrize(
    "cron, message",
    [
        ("* * * * *", TOO_OFTEN),
        ("*/15 * * * *", TOO_OFTEN),
        ("0,30 8 * * *", TOO_OFTEN),
        ("0-5 8 * * *", TOO_OFTEN),
        ("nope", NOT_VALID),
        ("", NOT_VALID),
        ("0 25 * * *", NOT_VALID),
        ("0 0 31 2 *", NOT_VALID),  # 31 February never comes
        ("@hourly", NOT_VALID),
        ("0 8 * * * *", NOT_VALID),  # six fields: the sixth would be seconds
    ],
)
def test_other_schedules_are_refused(cron, message):
    with pytest.raises(ValueError) as refused:
        validate_schedule(cron)

    assert str(refused.value) == message

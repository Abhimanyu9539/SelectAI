"""When dashboards refresh by themselves: a 5-field cron expression in the app's time zone, at most once an hour."""

import re
import uuid
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from croniter import croniter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from selectai.appdb.models import Dashboard

NOT_VALID = "That schedule isn't valid."
TOO_OFTEN = "Pick a schedule that runs at most once an hour."


def validate_schedule(cron: str) -> None:
    """Raises ValueError, with a message for the user, for a schedule that can't be used."""
    fields = cron.split()
    # strict also refuses a date that never comes, such as 31 February: next_run would find nothing.
    if len(fields) != 5 or not croniter.is_valid(cron, strict=True):
        raise ValueError(NOT_VALID)
    if not re.fullmatch("[0-5]?[0-9]", fields[0]):  # one minute of the hour
        raise ValueError(TOO_OFTEN)


def next_run(cron: str, after: datetime, tz: str) -> datetime:
    """The first run after that moment, in UTC. The schedule is read in tz, so 08:00 stays 08:00 all year there."""
    return croniter(cron, after.astimezone(ZoneInfo(tz))).get_next(datetime).astimezone(UTC)


async def due_dashboards(session: AsyncSession, now: datetime, tz: str) -> list[uuid.UUID]:
    """The dashboards whose refresh is due, each returned to one caller only.

    Their next refresh is set from now, so after a worker was down for days a dashboard refreshes once, not once for
    every run it missed.
    """
    due = await session.scalars(
        select(Dashboard).where(Dashboard.next_refresh_at <= now).with_for_update(skip_locked=True)
    )
    dashboards = list(due)
    for dashboard in dashboards:
        dashboard.next_refresh_at = next_run(dashboard.schedule, now, tz)
    await session.commit()
    return [d.id for d in dashboards]

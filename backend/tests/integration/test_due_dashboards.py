"""Scheduled refreshes: setting a schedule over the API, and the worker task that refreshes what is due."""

import asyncio
from datetime import UTC, datetime, time, timedelta

import pytest
from sqlalchemy import func, select

from selectai.appdb.models import Dashboard, QueryRun, User
from selectai.appdb.session import session_factory
from selectai.dashboards.schedule import due_dashboards
from selectai.worker import tasks
from selectai.worker.celery_app import celery_app
from tests.fixtures.api import ADMIN, login
from tests.fixtures.dashboards import make_dashboard, make_report, user_by_email

pytestmark = pytest.mark.integration

DAILY = "0 8 * * *"
MILLS = "SELECT mill_code FROM mills ORDER BY mill_id"


@pytest.fixture
async def owner(db, setup) -> User:
    return await user_by_email(db, ADMIN)


async def signed_in(api, **settings):
    http = await api(**settings)
    await login(http, ADMIN)
    return http


async def scheduled(db, owner, due_in: timedelta) -> Dashboard:
    """A dashboard that refreshes every day at 08:00, next at now + due_in."""
    return await make_dashboard(db, owner, schedule=DAILY, next_refresh_at=datetime.now(UTC) + due_in)


async def test_a_schedule_sets_the_next_refresh_in_the_apps_time_zone(api, setup):
    http = await signed_in(api, app_timezone="Asia/Kolkata")

    created = await http.post("/dashboards", json={"name": "D", "connection_id": "plant_db", "schedule": DAILY})
    url = f"/dashboards/{created.json()['id']}"
    renamed = await http.patch(url, json={"name": "Daily review"})
    changed = await http.patch(url, json={"schedule": "15 9 * * *"})
    cleared = await http.patch(url, json={"schedule": None})

    assert [r.status_code for r in (created, renamed, changed, cleared)] == [201, 200, 200, 200]
    first, second = (datetime.fromisoformat(r.json()["next_refresh_at"]) for r in (created, changed))
    # 08:00 and 09:15 in India.
    assert (created.json()["schedule"], first.time()) == (DAILY, time(2, 30))
    assert (changed.json()["schedule"], second.time()) == ("15 9 * * *", time(3, 45))
    for next_refresh in (first, second):
        assert timedelta(0) < next_refresh - datetime.now(UTC) <= timedelta(days=1)
    assert renamed.json() == {**created.json(), "name": "Daily review"}
    assert (cleared.json()["schedule"], cleared.json()["next_refresh_at"]) == (None, None)


@pytest.mark.parametrize(
    "schedule, message",
    [
        ("* * * * *", "Pick a schedule that runs at most once an hour."),
        ("nope", "That schedule isn't valid."),
    ],
)
async def test_a_schedule_that_cant_be_used_gives_422(api, db, owner, schedule, message):
    dashboard = await scheduled(db, owner, timedelta(hours=5))
    http = await signed_in(api)
    before = (await http.get(f"/dashboards/{dashboard.id}")).json()

    changed = await http.patch(f"/dashboards/{dashboard.id}", json={"name": "New name", "schedule": schedule})
    created = await http.post("/dashboards", json={"name": "D", "connection_id": "plant_db", "schedule": schedule})

    for r in (changed, created):
        assert (r.status_code, r.json()) == (422, {"detail": message})
    assert (await http.get(f"/dashboards/{dashboard.id}")).json() == before
    assert await db.scalar(select(func.count()).select_from(Dashboard)) == 1


async def test_a_worker_that_was_down_for_days_refreshes_once(db, owner):
    late = await scheduled(db, owner, timedelta(days=-3))
    await scheduled(db, owner, timedelta(hours=5))
    await make_dashboard(db, owner)  # no schedule
    now = datetime.now(UTC)

    assert await due_dashboards(db, now, "UTC") == [late.id]
    assert await due_dashboards(db, now, "UTC") == []

    await db.refresh(late)
    assert now < late.next_refresh_at <= now + timedelta(days=1)


async def test_a_dashboard_another_worker_is_starting_is_left_to_it(db, owner):
    late = await scheduled(db, owner, timedelta(minutes=-1))
    async with session_factory(db.bind)() as other_worker:
        await other_worker.execute(select(Dashboard).where(Dashboard.id == late.id).with_for_update())

        assert await asyncio.wait_for(due_dashboards(db, datetime.now(UTC), "UTC"), timeout=5) == []


async def test_the_task_refreshes_what_is_due_except_manual_reports(db, service, owner, eager_worker):
    due = await scheduled(db, owner, timedelta(minutes=-1))
    later = await scheduled(db, owner, timedelta(hours=5))
    reports = [await make_report(db, service, d, owner, MILLS) for d in (due, due, due, later)]
    first, second, manual, _ = reports
    manual.refresh_mode = "manual"
    await db.commit()
    before = {r.id: r.last_result_id for r in reports}

    # The task calls asyncio.run, so keep it off this test's event loop.
    queued = await asyncio.to_thread(lambda: tasks.refresh_due_dashboards.apply().get())
    queued_again = await asyncio.to_thread(lambda: tasks.refresh_due_dashboards.apply().get())

    for report in reports:
        await db.refresh(report)
    assert {r.id for r in reports if r.last_result_id != before[r.id]} == {first.id, second.id}
    assert [r.status for r in reports] == ["ok"] * 4
    assert (queued, queued_again) == (2, 0)
    assert await db.scalar(select(func.count()).select_from(QueryRun)) == len(reports) + 2


def test_beat_sends_tasks_that_exist():
    sent = {entry["task"] for entry in celery_app.conf.beat_schedule.values()}

    assert sent == {"selectai.purge_expired", "selectai.refresh_due_dashboards"}
    assert sent <= celery_app.tasks.keys()

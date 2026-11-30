"""Refreshing over the API: anyone who may view a dashboard can refresh it, and it always runs as the owner.

The app refreshes in this process before it replies, so a report is done by the time the test looks at it.
"""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from selectai.appdb.models import Dashboard, QueryRun, Report, User
from selectai.appdb.saved_queries import create_saved_query
from selectai.dashboards.store import create_report
from tests.fixtures.api import ADMIN, OTHER, STAFF, login
from tests.fixtures.dashboards import make_dashboard, restrict, share_with, user_by_email

pytestmark = pytest.mark.integration

MILLS = "SELECT mill_code FROM mills ORDER BY mill_id"
GRID = {"x": 0, "y": 0, "w": 6, "h": 6}


@pytest.fixture
async def owner(db, setup) -> User:
    return await user_by_email(db, ADMIN)


@pytest.fixture
async def dashboard(db, owner) -> Dashboard:
    """The admin's dashboard, shared with the staff user."""
    dashboard = await make_dashboard(db, owner)
    await share_with(db, dashboard, await user_by_email(db, STAFF))
    return dashboard


async def add_report(db, dashboard, refresh_mode="with_dashboard") -> Report:
    """A report that has never run."""
    saved = await create_saved_query(db, dashboard.owner_id, "plant_db", "Which mills?", MILLS, None)
    return await create_report(db, dashboard.id, saved.id, "Mills", None, GRID, refresh_mode, status="new")


@pytest.fixture
async def first(db, dashboard) -> Report:
    return await add_report(db, dashboard)


@pytest.fixture
async def second(db, dashboard) -> Report:
    return await add_report(db, dashboard, refresh_mode="manual")


async def signed_in(api, email):
    http = await api()
    await login(http, email)
    return http


async def shown(http, dashboard) -> dict[str, dict]:
    """Report id -> the report as the dashboard shows it."""
    return {r["id"]: r for r in (await http.get(f"/dashboards/{dashboard.id}")).json()["reports"]}


async def set_refreshing(db, report: Report, started_at: datetime) -> None:
    report.status, report.refresh_started_at = "refreshing", started_at
    await db.commit()


async def run_owners(db) -> list:
    """Whose access each run used."""
    return list(await db.scalars(select(QueryRun.user_id)))


async def test_a_viewer_refreshes_every_report_as_the_owner(api, db, dashboard, owner, first, second):
    http = await signed_in(api, STAFF)

    r = await http.post(f"/dashboards/{dashboard.id}/refresh")

    assert r.status_code == 202
    assert r.json().keys() == {"queued"} and sorted(r.json()["queued"]) == sorted([str(first.id), str(second.id)])
    reports = await shown(http, dashboard)
    assert [s["status"] for s in reports.values()] == ["ok", "ok"]
    for report in reports.values():
        result = await http.get(f"/dashboards/{dashboard.id}/results/{report['last_result_id']}")
        assert result.json()["rows"] == [["M1"], ["M2"], ["M3"], ["M4"]]
    assert await run_owners(db) == [owner.id, owner.id]


async def test_a_viewer_refreshes_one_report(api, db, dashboard, owner, first, second):
    http = await signed_in(api, STAFF)

    r = await http.post(f"/reports/{second.id}/refresh")

    assert (r.status_code, r.json()) == (202, {"queued": [str(second.id)]})
    reports = await shown(http, dashboard)
    assert (reports[str(first.id)]["status"], reports[str(second.id)]["status"]) == ("new", "ok")
    assert await run_owners(db) == [owner.id]


async def test_a_report_that_is_refreshing_isnt_started_again(api, db, dashboard, first, second):
    await set_refreshing(db, first, datetime.now(UTC))
    http = await signed_in(api, ADMIN)

    one = await http.post(f"/reports/{first.id}/refresh")
    every = await http.post(f"/dashboards/{dashboard.id}/refresh")

    assert (one.status_code, one.json()) == (409, {"detail": "This report is already refreshing."})
    assert (every.status_code, every.json()) == (202, {"queued": [str(second.id)]})
    assert (await shown(http, dashboard))[str(first.id)]["status"] == "refreshing"
    assert len(await run_owners(db)) == 1


async def test_a_refresh_that_never_ended_can_be_started_again(api, db, dashboard, first):
    await set_refreshing(db, first, datetime.now(UTC) - timedelta(minutes=11))
    http = await signed_in(api, ADMIN)

    r = await http.post(f"/reports/{first.id}/refresh")

    assert (r.status_code, r.json()) == (202, {"queued": [str(first.id)]})
    assert (await shown(http, dashboard))[str(first.id)]["status"] == "ok"


async def test_only_those_who_may_view_the_dashboard_refresh_it(api, db, dashboard, first):
    http = await signed_in(api, OTHER)
    stranger = [
        await http.post(f"/dashboards/{dashboard.id}/refresh"),
        await http.post(f"/reports/{first.id}/refresh"),
    ]
    await restrict(db, "staff", ["coils"])
    await login(http, STAFF)
    without_access = [
        await http.post(f"/dashboards/{dashboard.id}/refresh"),
        await http.post(f"/reports/{first.id}/refresh"),
    ]

    assert [(r.status_code, r.json()["detail"]) for r in stranger] == [
        (404, "Dashboard not found."),
        (404, "Report not found."),
    ]
    refused = (403, "You don't have access to the data on this dashboard.")
    assert [(r.status_code, r.json()["detail"]) for r in without_access] == [refused, refused]
    assert await run_owners(db) == []


async def test_a_pinned_saved_query_gets_its_first_refresh(api, db, dashboard, owner):
    saved = await create_saved_query(db, owner.id, "plant_db", "Which mills?", MILLS, None)
    http = await signed_in(api, ADMIN)

    r = await http.post(f"/dashboards/{dashboard.id}/reports", json={"saved_query_id": str(saved.id)})

    assert r.status_code == 201
    report = (await shown(http, dashboard))[r.json()["id"]]
    assert (report["status"], report["last_result_id"] is not None) == ("ok", True)
    assert await run_owners(db) == [owner.id]

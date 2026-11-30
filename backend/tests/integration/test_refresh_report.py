"""Refreshing a report: its saved SQL runs again as the dashboard's owner, with the owner's access as it is now.

A refresh that doesn't end "ok" keeps the result the report had (Review Focus 3).
"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, func, select, update

from selectai.appdb.models import Connection, ConnectionAccess, Dashboard, QueryRun, Report, SavedQuery, User
from selectai.connections.registry import set_scan_limit, set_user_scan_limit
from selectai.dashboards.refresh import RefreshDeps, claim_for_refresh, refresh_report
from selectai.query.context import query_context_for
from tests.fixtures.api import STAFF
from tests.fixtures.dashboards import make_dashboard, make_report, restrict, user_by_email

pytestmark = pytest.mark.integration

MILLS = "SELECT mill_code FROM mills ORDER BY mill_id"
COILS = "SELECT COUNT(*) AS coils FROM coils"
COUNT_EVENTS = "SELECT COUNT(*) FROM coil_events"  # 138,240 rows scanned
STALE_AFTER_S = 600


@pytest.fixture
def deps(service) -> RefreshDeps:
    return RefreshDeps(service.session_factory, service, client=None, settings=service.settings)


@pytest.fixture
async def owner(db, setup) -> User:
    """A staff user who may scan every table of PLANT_DB."""
    await set_scan_limit(db, "staff", "plant_db", 5_000_000)
    return await user_by_email(db, STAFF)


@pytest.fixture
async def dashboard(db, owner) -> Dashboard:
    return await make_dashboard(db, owner)


async def claim(db, *reports: Report, now: datetime | None = None) -> list[uuid.UUID]:
    return await claim_for_refresh(db, [r.id for r in reports], now or datetime.now(UTC), STALE_AFTER_S)


async def runs(db) -> int:
    return await db.scalar(select(func.count()).select_from(QueryRun))


async def refresh(db, deps, report: Report) -> str:
    """Claim and refresh it, as every caller does, then load what was stored."""
    assert await claim(db, report) == [report.id]
    status = await refresh_report(deps, report.id)
    await db.refresh(report)
    assert (report.status, report.refresh_started_at) == (status, None)
    return status


async def test_a_refresh_stores_a_new_result_and_runs_as_the_owner(db, deps, service, dashboard, owner):
    report = await make_report(db, service, dashboard, owner, MILLS)
    first_run, first_result = report.last_run_id, report.last_result_id
    report.status_detail = {"reason": "The last refresh failed."}
    report.last_refreshed_at = datetime.now(UTC) - timedelta(days=1)
    await db.commit()

    assert await refresh(db, deps, report) == "ok"

    run = await db.get(QueryRun, report.last_run_id)
    assert (run.user_id, run.report_id, run.saved_query_id) == (owner.id, report.id, report.saved_query_id)
    assert (run.status, run.result_id) == ("ok", report.last_result_id)
    assert first_run != report.last_run_id and first_result != report.last_result_id
    assert len((await service.store.get(str(report.last_result_id))).rows) == 4
    assert report.status_detail is None
    assert datetime.now(UTC) - report.last_refreshed_at < timedelta(minutes=1)


async def test_an_over_limit_report_waits_for_approval_and_keeps_its_result(db, deps, service, dashboard, owner):
    report = await make_report(db, service, dashboard, owner, COUNT_EVENTS)
    before = (report.last_run_id, report.last_result_id, report.last_refreshed_at)
    assert report.last_result_id is not None
    await set_user_scan_limit(db, owner.id, "plant_db", 100_000)

    assert await refresh(db, deps, report) == "needs_approval"

    detail = report.status_detail
    assert detail.keys() == {"rows_scanned_estimate", "scan_limit", "estimated_time", "tables"}
    assert (detail["scan_limit"], detail["tables"]) == (100_000, ["coil_events"])
    assert detail["rows_scanned_estimate"] > 100_000
    assert detail["estimated_time"] == "under a second"
    assert (report.last_run_id, report.last_result_id, report.last_refreshed_at) == before


async def test_an_owner_who_lost_a_table_gets_a_failed_report(db, deps, service, dashboard, owner):
    report = await make_report(db, service, dashboard, owner, COILS)
    before = report.last_result_id
    await restrict(db, "staff", ["mills"])

    assert await refresh(db, deps, report) == "failed"

    assert "'coils' isn't available" in report.status_detail["reason"]
    assert report.last_result_id == before


async def test_a_query_the_database_stops_gives_a_failed_report(db, deps, service, dashboard, owner):
    report = await make_report(db, service, dashboard, owner, "SELECT 1 / (mill_id - mill_id) FROM mills")

    assert await refresh(db, deps, report) == "failed"

    assert report.status_detail == {"reason": "division by zero"}


@pytest.mark.parametrize(
    "change, reason",
    [
        (
            update(User).where(User.email == STAFF).values(is_active=False),
            "The dashboard owner's account is turned off.",
        ),
        (
            delete(ConnectionAccess).where(ConnectionAccess.role == "staff"),
            "The dashboard owner no longer has access to this database.",
        ),
        (update(Connection).values(status="disabled"), "This database is turned off."),
    ],
    ids=["owner turned off", "owner without access", "database turned off"],
)
async def test_nothing_runs_when_the_owner_or_the_database_is_off(db, deps, service, dashboard, owner, change, reason):
    report = await make_report(db, service, dashboard, owner, MILLS)
    before, runs_before = report.last_result_id, await runs(db)
    await db.execute(change)
    await db.commit()

    assert await refresh(db, deps, report) == "failed"

    assert report.status_detail == {"reason": reason}
    assert report.last_result_id == before
    assert await runs(db) == runs_before


async def test_saved_sql_changed_to_a_delete_is_rejected(db, deps, service, dashboard, owner):
    report = await make_report(db, service, dashboard, owner, MILLS)
    await db.execute(update(SavedQuery).values(sql="DELETE FROM mills"))
    await db.commit()

    assert await refresh(db, deps, report) == "failed"

    run = (await db.scalars(select(QueryRun).where(QueryRun.sql == "DELETE FROM mills"))).one()
    assert (run.status, run.report_id) == ("rejected", report.id)
    assert report.status_detail == {"reason": run.error}
    ctx = await query_context_for(db, owner.id, owner.role, "plant_db")
    assert (await service.run(ctx, "SELECT COUNT(*) FROM mills")).result.rows == [[4]]


@pytest.mark.parametrize("removed", [[Report], [Report, SavedQuery]], ids=["report", "report and saved query"])
async def test_a_report_removed_during_its_refresh_still_leaves_its_run(
    db, deps, service, dashboard, owner, monkeypatch, removed
):
    report = await make_report(db, service, dashboard, owner, MILLS)
    saved_query_id = report.saved_query_id
    await db.execute(delete(QueryRun))
    await claim(db, report)
    run_query = service.run

    async def remove_then_run(ctx, sql):
        for model in removed:
            await db.execute(delete(model))
        await db.commit()
        return await run_query(ctx, sql)

    monkeypatch.setattr(service, "run", remove_then_run)

    assert await refresh_report(deps, report.id) == "removed"

    run = (await db.scalars(select(QueryRun))).one()
    assert (run.status, run.user_id, run.sql) == ("ok", owner.id, MILLS)
    assert (run.report_id, run.saved_query_id) == (None, None if SavedQuery in removed else saved_query_id)


async def test_a_report_removed_before_its_refresh_runs_nothing(db, deps, setup):
    assert await refresh_report(deps, uuid.uuid4()) == "removed"

    assert await runs(db) == 0


async def test_a_report_is_claimed_once_until_its_refresh_is_stale(db, service, dashboard, owner):
    first = await make_report(db, service, dashboard, owner, MILLS)
    second = await make_report(db, service, dashboard, owner, MILLS)
    now = datetime.now(UTC)

    assert await claim(db, first, now=now) == [first.id]
    await db.refresh(first)
    assert (first.status, first.refresh_started_at) == ("refreshing", now)

    assert await claim(db, first, now=now + timedelta(minutes=9)) == []
    assert await claim(db, first, second, now=now + timedelta(minutes=9)) == [second.id]
    # 11 minutes after the first claim: its worker must have crashed. The second one's may still be running.
    assert await claim(db, first, second, now=now + timedelta(minutes=11)) == [first.id]

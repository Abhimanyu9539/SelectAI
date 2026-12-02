"""'{today}' in a query: today's date, filled in on every run, so a saved query's period moves forward each day."""

from datetime import date

import pytest

from selectai.appdb.models import QueryRun
from selectai.connections.registry import set_scan_limit
from selectai.dashboards.refresh import RefreshDeps, refresh_report
from selectai.query.context import query_context_for
from selectai.query.service import QueryService
from tests.fixtures.api import STAFF
from tests.fixtures.dashboards import make_dashboard, make_report, user_by_email

pytestmark = pytest.mark.integration

LAST_14_DAYS = "SELECT MIN(prod_date) AS first, MAX(prod_date) AS last FROM coils WHERE prod_date BETWEEN DATE '{today}' - 14 AND DATE '{today}' - 1"
SUNDAY, MONDAY = date(2026, 12, 13), date(2026, 12, 14)


@pytest.fixture
def on(service):
    """on(day): the query service as it is on that day."""

    def on(day: date) -> QueryService:
        settings = service.settings.model_copy(update={"fixed_today": day})
        return QueryService(service.session_factory, service.store, settings, service.dispatcher)

    return on


@pytest.fixture
async def owner(db, setup):
    await set_scan_limit(db, "staff", "plant_db", 5_000_000)
    return await user_by_email(db, STAFF)


async def test_the_period_moves_with_the_day_and_the_query_is_kept_as_written(db, on, owner):
    ctx = await query_context_for(db, owner.id, owner.role, "plant_db")

    sunday = await on(SUNDAY).run(ctx, LAST_14_DAYS)
    monday = await on(MONDAY).run(ctx, LAST_14_DAYS)

    assert sunday.result.rows == [["2026-11-29", "2026-12-12"]]
    assert monday.result.rows == [["2026-11-30", "2026-12-13"]]
    run = await db.get(QueryRun, monday.run_id)
    assert run.sql == LAST_14_DAYS
    assert "2026-12-14" in run.final_sql and "{today}" not in run.final_sql


async def test_an_approval_holds_on_the_next_day(db, on, owner):
    await set_scan_limit(db, "staff", "plant_db", 100_000)
    ctx = await query_context_for(db, owner.id, owner.role, "plant_db")
    sql = "SELECT COUNT(*), DATE '{today}' FROM coil_events"
    assert (await on(SUNDAY).check(ctx, sql)).status == "needs_approval"

    await on(SUNDAY).record_approval(ctx, sql, approved_by=owner.id)

    assert (await on(MONDAY).check(ctx, sql)).status == "ok"


async def test_a_refreshed_report_moves_forward(db, on, owner, service):
    report = await make_report(db, on(SUNDAY), await make_dashboard(db, owner), owner, LAST_14_DAYS)
    monday = on(MONDAY)

    status = await refresh_report(RefreshDeps(service.session_factory, monday, None, monday.settings), report.id)

    await db.refresh(report)
    assert status == "ok"
    assert (await service.store.get(str(report.last_result_id))).rows == [["2026-11-30", "2026-12-13"]]

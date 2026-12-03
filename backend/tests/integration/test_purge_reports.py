"""The nightly purge and dashboards: a report keeps the result it shows, however old it is."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, update

from selectai.appdb.models import Conversation, Dashboard, QueryRun, Report, SavedQuery, User
from selectai.dashboards.refresh import RefreshDeps, claim_for_refresh, refresh_report
from selectai.worker.purge import purge_expired
from tests.fixtures.api import ADMIN
from tests.fixtures.dashboards import make_dashboard, make_report, user_by_email
from tests.integration.test_api_pin import pin
from tests.integration.test_api_saved_queries import answered

pytestmark = pytest.mark.integration

MILLS = "SELECT mill_code FROM mills ORDER BY mill_id"


@pytest.fixture
async def owner(db, setup) -> User:
    return await user_by_email(db, ADMIN)


@pytest.fixture
async def dashboard(db, owner) -> Dashboard:
    return await make_dashboard(db, owner)


async def purge_a_month_later(db) -> dict[str, int]:
    """Make everything 31 days old, then purge what is older than 30."""
    now = datetime.now(UTC)
    await db.execute(update(QueryRun).values(created_at=now - timedelta(days=31)))
    await db.execute(update(Conversation).values(updated_at=now - timedelta(days=31)))
    await db.commit()
    return await purge_expired(db, now, 30)


async def test_a_reports_latest_result_outlives_the_retention_window(db, service, dashboard, owner):
    report = await make_report(db, service, dashboard, owner, MILLS)
    first_run = report.last_run_id
    await claim_for_refresh(db, [report.id], datetime.now(UTC), 600)
    await refresh_report(RefreshDeps(service.session_factory, service, None, service.settings), report.id)
    await db.refresh(report)
    latest_run, result_id = report.last_run_id, str(report.last_result_id)
    assert latest_run != first_run

    assert await purge_a_month_later(db) == {"conversations": 0, "query_runs": 1}

    assert (await db.scalars(select(QueryRun.id))).all() == [latest_run]
    await service.store.redis.delete(f"result:{result_id}")
    result = await service.store.get(result_id)
    assert result.rows == [["M1"], ["M2"], ["M3"], ["M4"]]


async def test_a_report_without_a_run_keeps_no_run(db, service, dashboard, owner):
    """Its last_run_id is NULL, which must not stop the purge from deleting other runs."""
    report = await make_report(db, service, dashboard, owner, MILLS)
    await db.execute(update(Report).where(Report.id == report.id).values(last_run_id=None, last_result_id=None))

    assert await purge_a_month_later(db) == {"conversations": 0, "query_runs": 1}


async def test_a_pinned_conversation_goes_and_its_report_stays(api, db, dashboard):
    http, cid = await answered(api)
    pinned = (await pin(http, dashboard, conversation_id=cid, turn=1)).json()

    assert await purge_a_month_later(db) == {"conversations": 1, "query_runs": 0}

    assert await db.scalar(select(func.count()).select_from(Conversation)) == 0
    assert (await db.scalars(select(SavedQuery))).one().source_conversation_id is None
    shown = f"/dashboards/{dashboard.id}/results/{pinned['last_result_id']}"
    assert (await http.get(shown)).status_code == 200
    assert (await http.post(f"/reports/{pinned['id']}/refresh")).status_code == 202
    report = await db.get(Report, uuid.UUID(pinned["id"]), populate_existing=True)
    assert report.status == "ok"
    assert str(report.last_result_id) != pinned["last_result_id"]

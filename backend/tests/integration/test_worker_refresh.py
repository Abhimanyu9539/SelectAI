"""Refreshing on the Celery worker. The task runs in this process, on the test app database."""

import asyncio

import pytest

from selectai.appdb.models import Dashboard, QueryRun, User
from selectai.config import get_settings
from selectai.dashboards.dispatch import CeleryReportDispatcher
from selectai.query.context import query_context_for
from selectai.worker import tasks
from selectai.worker.celery_app import celery_app
from tests.fixtures.api import STAFF
from tests.fixtures.dashboards import make_dashboard, make_report, user_by_email

pytestmark = pytest.mark.integration

MILLS = "SELECT mill_code FROM mills ORDER BY mill_id"
COUNT_EVENTS = "SELECT COUNT(*) FROM coil_events"  # 138,240 rows scanned: over the staff limit


@pytest.fixture(autouse=True)
def worker(app_db, monkeypatch):
    """Tasks run when they are sent, on the test app database instead of the dev database."""
    settings = get_settings().model_copy(update={"app_db_url": app_db})
    monkeypatch.setattr(tasks, "get_settings", lambda: settings)
    celery_app.conf.task_always_eager = True
    yield
    celery_app.conf.task_always_eager = False


@pytest.fixture
async def owner(db, setup) -> User:
    return await user_by_email(db, STAFF)


@pytest.fixture
async def dashboard(db, owner) -> Dashboard:
    return await make_dashboard(db, owner)


async def refresh_on_worker(report_id) -> str:
    # The task calls asyncio.run, so keep it off this test's event loop.
    return await asyncio.to_thread(lambda: tasks.refresh_report_task.apply(args=[str(report_id)]).get())


async def test_the_task_refreshes_a_report(db, service, dashboard, owner):
    report = await make_report(db, service, dashboard, owner, MILLS)
    before = report.last_result_id

    assert await refresh_on_worker(report.id) == "ok"

    await db.refresh(report)
    run = await db.get(QueryRun, report.last_run_id)
    assert report.last_result_id == run.result_id != before
    assert (run.user_id, run.report_id) == (owner.id, report.id)


async def test_the_dispatcher_sends_a_task_for_each_report(db, service, dashboard, owner):
    reports = [await make_report(db, service, dashboard, owner, MILLS) for _ in range(2)]
    before = [r.last_result_id for r in reports]

    await CeleryReportDispatcher().enqueue([r.id for r in reports])

    for report, old_result in zip(reports, before, strict=True):
        await db.refresh(report)
        assert (report.status, report.last_result_id != old_result) == ("ok", True)


async def test_an_approved_large_query_runs_inside_the_task(db, service, dashboard, owner, monkeypatch):
    """A task that sent another task and waited for it would hang a worker that runs one at a time."""
    report = await make_report(db, service, dashboard, owner, COUNT_EVENTS)
    assert report.status == "new"  # over the limit, so it has no result yet
    ctx = await query_context_for(db, owner.id, owner.role, "plant_db")
    await service.record_approval(ctx, COUNT_EVENTS, approved_by=owner.id)

    def refuse(*args, **kwargs):
        raise AssertionError("sent another task")

    monkeypatch.setattr(tasks.run_approved_query, "apply_async", refuse)

    assert await refresh_on_worker(report.id) == "ok"


def test_a_queued_refresh_expires_when_its_claim_does():
    """After that the report can be claimed and queued again, so the old message must not run as well."""
    assert tasks.refresh_report_task.expires == get_settings().refresh_stale_after_s

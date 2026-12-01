"""The insight a refresh writes under a report. It must not cost money when it's off, or break a refresh (Focus 5)."""

import asyncio
import json
from contextlib import nullcontext
from datetime import UTC, datetime

import pytest

from selectai.appdb.models import Report, User
from selectai.dashboards import refresh
from selectai.dashboards.refresh import RefreshDeps, claim_for_refresh, refresh_report
from selectai.worker import tasks
from tests.fakes import FakeAnthropic, msg
from tests.fixtures.api import STAFF
from tests.fixtures.dashboards import make_dashboard, make_report, restrict, user_by_email

pytestmark = pytest.mark.integration

MILLS = "SELECT mill_code FROM mills ORDER BY mill_id"
LINE = "Mill 3 had more downtime than the other three mills together."
OLD = "About the old data."


@pytest.fixture
async def owner(db, setup) -> User:
    return await user_by_email(db, STAFF)


async def report_with_old_insight(db, service, owner, chart=None, **dashboard_fields) -> Report:
    dashboard = await make_dashboard(db, owner, **dashboard_fields)
    report = await make_report(db, service, dashboard, owner, MILLS, chart)
    report.insight = OLD
    await db.commit()
    return report


async def refreshed(db, service, report: Report, client: FakeAnthropic) -> Report:
    """The report after claiming and refreshing it with this model client."""
    await claim_for_refresh(db, [report.id], datetime.now(UTC), 600)
    await refresh_report(RefreshDeps(service.session_factory, service, client, service.settings), report.id)
    await db.refresh(report)
    return report


def saying(text: str) -> FakeAnthropic:
    return FakeAnthropic([msg({"type": "text", "text": text}, stop_reason="end_turn")])


async def test_a_refresh_writes_an_insight_about_the_new_result(db, service, owner):
    chart = {
        "type": "bar",
        "title": "Mills",
        "x": "mill_code",
        "y": [],
        "split_by": None,
        "y_unit": None,
        "highlight": None,
        "reason": "bar",
    }
    report = await report_with_old_insight(db, service, owner, chart)
    client = saying(LINE)

    await refreshed(db, service, report, client)

    assert (report.status, report.insight) == ("ok", LINE)
    (request,) = client.requests
    data = json.loads(request["messages"][0]["content"])
    assert (data["report"], data["chart"]["x"]) == ("Coils per mill", "mill_code")
    assert (data["result_id"], data["row_count"]) == (str(report.last_result_id), 4)


async def test_with_insights_off_there_is_no_call_and_the_old_one_goes(db, service, owner):
    report = await report_with_old_insight(db, service, owner, insights_on=False)
    client = saying(LINE)

    await refreshed(db, service, report, client)

    assert (report.status, report.insight) == ("ok", None)
    assert client.requests == []


async def test_a_model_error_leaves_the_report_refreshed(db, service, owner, caplog):
    report = await report_with_old_insight(db, service, owner)
    before = report.last_result_id

    await refreshed(db, service, report, FakeAnthropic([RuntimeError("model down")]))

    assert (report.status, report.status_detail, report.insight) == ("ok", None, None)
    assert report.last_result_id != before
    assert f"No insight for report {report.id}" in caplog.text


async def test_a_model_that_never_answers_leaves_the_report_refreshed(db, service, owner, monkeypatch):
    """Otherwise the report would stay "refreshing" until its claim goes stale."""
    monkeypatch.setattr(refresh, "INSIGHT_TIMEOUT_S", 0.05)
    report = await report_with_old_insight(db, service, owner)
    client = FakeAnthropic([msg(stop_reason="end_turn")], gate=asyncio.Event())

    await asyncio.wait_for(refreshed(db, service, report, client), timeout=10)

    assert (report.status, report.insight) == ("ok", None)
    assert len(client.requests) == 1


async def test_a_failed_refresh_keeps_the_insight_with_the_result_it_is_about(db, service, owner):
    report = await report_with_old_insight(db, service, owner)
    await restrict(db, "staff", ["coils"])
    client = saying(LINE)

    await refreshed(db, service, report, client)

    assert (report.status, report.insight) == ("failed", OLD)
    assert client.requests == []


async def test_the_worker_writes_insights_too(db, service, owner, eager_worker, monkeypatch):
    report = await report_with_old_insight(db, service, owner)
    monkeypatch.setattr(tasks, "make_client", lambda settings: nullcontext(saying(LINE)))

    # The task calls asyncio.run, so keep it off this test's event loop.
    await asyncio.to_thread(lambda: tasks.refresh_report_task.apply(args=[str(report.id)]).get())

    await db.refresh(report)
    assert (report.status, report.insight) == ("ok", LINE)

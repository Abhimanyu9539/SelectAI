"""An over-limit report: its owner or an admin approves its SQL, or the owner puts a narrower answer in its place.

The app refreshes in this process before it replies, and only the model is scripted.
"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, func, select, update

from selectai.appdb.accounts import create_user
from selectai.appdb.models import (
    Approval,
    Connection,
    ConnectionAccess,
    Conversation,
    Dashboard,
    QueryRun,
    Report,
    SavedQuery,
    User,
)
from selectai.catalog.sync import sync_schema
from selectai.config import get_settings
from selectai.connections.registry import set_scan_limit, set_user_scan_limit
from selectai.dashboards.refresh import RefreshDeps, claim_for_refresh, refresh_report
from tests.fakes import FakeAnthropic
from tests.fixtures.answers import GOOD_ANSWER
from tests.fixtures.api import ADMIN, OTHER, PASSWORD, STAFF, login, sql_keys_in, start, wait_for
from tests.fixtures.dashboards import make_dashboard, make_report, restrict, share_with, user_by_email
from tests.integration.test_api_pin import turn
from tests.integration.test_api_saved_queries import answered

pytestmark = pytest.mark.integration

COUNT_EVENTS = "SELECT COUNT(*) FROM coil_events"  # 138,240 rows scanned
MILLS = "SELECT mill_code FROM mills ORDER BY mill_id"
CHART = {**GOOD_ANSWER["chart"], "highlight": None}
LAST_7_DAYS = "How many coils per mill? Only include the last 7 days."
REFRESHING = {"detail": "This report is already refreshing."}


@pytest.fixture
async def owner(db, setup) -> User:
    """A staff user who may scan every table of PLANT_DB."""
    await set_scan_limit(db, "staff", "plant_db", 5_000_000)
    return await user_by_email(db, STAFF)


@pytest.fixture
async def dashboard(db, owner) -> Dashboard:
    """The staff user's dashboard, shared with the admin."""
    dashboard = await make_dashboard(db, owner)
    await share_with(db, dashboard, await user_by_email(db, ADMIN))
    return dashboard


async def make_waiting(db, service, dashboard, owner) -> Report:
    """A report that had a result, and went over the limit its owner has now."""
    report = await make_report(db, service, dashboard, owner, COUNT_EVENTS)
    assert report.status == "ok"
    await set_user_scan_limit(db, owner.id, "plant_db", 100_000)
    await claim_for_refresh(db, [report.id], datetime.now(UTC), 600)
    await refresh_report(RefreshDeps(service.session_factory, service, None, service.settings), report.id)
    await db.refresh(report)
    assert report.status == "needs_approval"
    return report


@pytest.fixture
async def waiting(db, service, dashboard, owner) -> Report:
    return await make_waiting(db, service, dashboard, owner)


async def signed_in(api, email, client=None):
    http = await api(client)
    await login(http, email)
    return http


async def shown(http, dashboard) -> dict:
    """The dashboard's only report, as the dashboard shows it."""
    r = await http.get(f"/dashboards/{dashboard.id}")
    [report] = r.json()["reports"]
    return report


async def approvals(db) -> list[tuple]:
    """(whose query, who approved it)"""
    return [(a.user_id, a.approved_by) for a in await db.scalars(select(Approval))]


async def count(db, model) -> int:
    return await db.scalar(select(func.count()).select_from(model))


async def replace_source(http, report, cid, turn=1):
    return await http.put(f"/reports/{report.id}/source", json={"conversation_id": str(cid), "turn": turn})


async def test_the_owner_approves_once_and_it_keeps_refreshing(api, db, dashboard, owner, waiting):
    old_result = waiting.last_result_id
    http = await signed_in(api, STAFF)

    r = await http.post(f"/reports/{waiting.id}/approve")
    approved = await shown(http, dashboard)
    again = await http.post(f"/reports/{waiting.id}/refresh")
    refreshed = await shown(http, dashboard)

    assert (r.status_code, r.json()) == (202, {"queued": [str(waiting.id)]})
    assert (approved["status"], approved["status_detail"]) == ("ok", None)
    assert approved["last_result_id"] != str(old_result)
    assert (again.status_code, refreshed["status"]) == (202, "ok")
    assert refreshed["last_result_id"] != approved["last_result_id"]
    assert await approvals(db) == [(owner.id, owner.id)]
    assert sql_keys_in([approved, refreshed]) == []


async def test_an_admin_approves_and_it_still_runs_as_the_owner(api, db, dashboard, owner, waiting):
    admin = await user_by_email(db, ADMIN)
    http = await signed_in(api, ADMIN)

    r = await http.post(f"/reports/{waiting.id}/approve")

    assert r.status_code == 202
    assert (await shown(http, dashboard))["status"] == "ok"
    assert await approvals(db) == [(owner.id, admin.id)]
    assert list(await db.scalars(select(QueryRun.user_id).distinct())) == [owner.id]


async def test_nobody_else_approves(api, db, dashboard, waiting):
    await create_user(db, "pat@local.test", "Pat Lee", "staff", PASSWORD)
    await share_with(db, dashboard, await user_by_email(db, "pat@local.test"))
    http = await signed_in(api, "pat@local.test")

    as_viewer = await http.post(f"/reports/{waiting.id}/approve")
    status = (await shown(http, dashboard))["status"]
    await login(http, OTHER)  # an admin who isn't on the share list
    as_stranger = await http.post(f"/reports/{waiting.id}/approve")

    assert (as_viewer.status_code, as_viewer.json()) == (
        403,
        {"detail": "Only the dashboard owner or an admin can approve this report."},
    )
    assert (as_stranger.status_code, as_stranger.json()) == (404, {"detail": "Report not found."})
    assert (status, await approvals(db)) == ("needs_approval", [])


async def test_changed_sql_needs_a_new_approval(api, db, service, owner):
    admin = await user_by_email(db, ADMIN)
    dashboard = await make_dashboard(db, admin)
    report = await make_waiting(db, service, dashboard, admin)
    http = await signed_in(api, ADMIN)
    await http.post(f"/reports/{report.id}/approve")
    assert (await shown(http, dashboard))["status"] == "ok"

    changed = await http.patch(
        f"/saved-queries/{report.saved_query_id}", json={"sql": f"{COUNT_EVENTS} WHERE event_id > 0"}
    )
    await http.post(f"/reports/{report.id}/refresh")

    assert changed.status_code == 200
    assert (await shown(http, dashboard))["status"] == "needs_approval"
    assert len(await approvals(db)) == 1


async def test_only_a_report_that_waits_is_approved(api, db, service, dashboard, owner):
    report = await make_report(db, service, dashboard, owner, MILLS)
    http = await signed_in(api, STAFF)

    r = await http.post(f"/reports/{report.id}/approve")

    assert (r.status_code, r.json()) == (409, {"detail": "This report doesn't need approval."})
    assert await approvals(db) == []


@pytest.mark.parametrize(
    "change, status, reason",
    [
        (
            update(User).where(User.email == STAFF).values(is_active=False),
            409,
            "The dashboard owner's account is turned off.",
        ),
        (
            delete(ConnectionAccess).where(ConnectionAccess.role == "staff"),
            409,
            "The dashboard owner no longer has access to this database.",
        ),
        (update(Connection).values(status="disabled"), 409, "This database is turned off."),
        (
            update(ConnectionAccess).where(ConnectionAccess.role == "staff").values(allowed_tables=["mills"]),
            422,
            "'coil_events' isn't available",
        ),
    ],
    ids=["owner turned off", "owner without access", "database turned off", "owner without the table"],
)
async def test_an_admin_cant_approve_what_the_owner_cant_run(api, db, dashboard, waiting, change, status, reason):
    await db.execute(change)
    await db.commit()
    http = await signed_in(api, ADMIN)

    r = await http.post(f"/reports/{waiting.id}/approve")

    assert r.status_code == status
    assert reason in r.json()["detail"]
    assert await approvals(db) == []


async def test_the_owner_puts_a_narrower_answer_in_its_place(api, db, dashboard, owner, waiting):
    old_query, old_result = waiting.saved_query_id, waiting.last_result_id
    waiting.insight = "About the old data."
    await db.commit()
    http = await signed_in(api, STAFF, FakeAnthropic(turn()))

    narrow = await http.post(f"/reports/{waiting.id}/narrow")

    assert (narrow.status_code, narrow.json().keys()) == (201, {"conversation_id"})
    cid = narrow.json()["conversation_id"]
    conversation = await wait_for(http, cid, "answered", "failed")
    assert conversation.json()["status"] == "answered", conversation.json()["error"]
    assert conversation.json()["events"][0]["payload"]["question"] == LAST_7_DAYS
    row = await db.get(Conversation, uuid.UUID(cid))
    assert (row.user_id, row.connection_id) == (owner.id, "plant_db")

    replaced = await replace_source(http, waiting, cid)

    assert replaced.status_code == 200
    report = replaced.json()
    assert report == await shown(http, dashboard)
    assert (report["id"], report["name"]) == (str(waiting.id), "Coils per mill")
    assert (report["status"], report["status_detail"], report["insight"]) == ("ok", None, None)
    assert (report["chart_spec"], report["source_question"]) == (CHART, LAST_7_DAYS)
    run = (await db.scalars(select(QueryRun).where(QueryRun.conversation_id == row.id))).one()
    assert report["last_result_id"] == str(run.result_id) != str(old_result)
    await db.refresh(waiting)
    assert (waiting.last_run_id, waiting.refresh_started_at) == (run.id, None)
    assert waiting.saved_query_id != old_query
    assert await db.get(SavedQuery, old_query) is not None
    for r in (narrow, conversation, replaced):
        assert sql_keys_in(r.json()) == []
        assert "SELECT" not in r.text


async def test_an_ok_report_takes_another_answer_too(api, db, service, dashboard, owner):
    report = await make_report(db, service, dashboard, owner, MILLS)
    http, cid = await answered(api, STAFF)

    r = await replace_source(http, report, cid)
    refreshed = await http.post(f"/reports/{report.id}/refresh")

    assert (r.status_code, r.json()["status"]) == (200, "ok")
    assert refreshed.status_code == 202  # nothing left it "refreshing"
    assert (await shown(http, dashboard))["status"] == "ok"


@pytest.mark.parametrize(
    ("chart", "name", "kept"),
    [
        ({**CHART, "title": "Coils, last 30 days"}, "Coils, last 30 days", False),
        (None, "How many coils per mill?", False),  # without a chart, a report starts with the question as its name
        ({**CHART, "title": "Coils, last 30 days"}, "Morning coils", True),
    ],
)
async def test_a_name_nobody_changed_follows_the_new_answer(api, db, service, dashboard, owner, chart, name, kept):
    report = await make_report(db, service, dashboard, owner, MILLS, chart)
    report.name = name
    await db.commit()
    http, cid = await answered(api, STAFF)

    r = await replace_source(http, report, cid)

    assert (r.status_code, r.json()["name"]) == (200, name if kept else CHART["title"])
    assert (await shown(http, dashboard))["name"] == r.json()["name"]


async def test_only_the_owner_narrows_or_replaces(api, db, dashboard, waiting):
    http, cid = await answered(api, ADMIN)  # on the share list

    responses = [await http.post(f"/reports/{waiting.id}/narrow"), await replace_source(http, waiting, cid)]

    refused = (403, "Only the dashboard owner can change it.")
    assert [(r.status_code, r.json()["detail"]) for r in responses] == [refused, refused]
    assert (await count(db, Conversation), await count(db, SavedQuery)) == (1, 1)


async def test_the_answer_must_be_the_owners_own(api, db, dashboard, waiting):
    http, cid = await answered(api, ADMIN)
    await login(http, STAFF)

    responses = [await replace_source(http, waiting, cid), await replace_source(http, waiting, uuid.uuid4())]

    assert [(r.status_code, r.json()["detail"]) for r in responses] == [(404, "Conversation not found.")] * 2
    assert await count(db, SavedQuery) == 1


async def test_the_answer_must_fit_the_dashboard(api, db, service, dashboard, owner):
    """The same checks as for pinning an answer."""
    await sync_schema(db, "quality_db", get_settings().quality_db_ro_url)
    report = await make_report(db, service, dashboard, owner, MILLS)
    script = turn("SELECT COUNT(*) AS inspections FROM inspections", {**GOOD_ANSWER, "chart": None})
    http = await signed_in(api, STAFF, FakeAnthropic([*script, *turn()]))
    quality = await start(http, "How many inspections?", "quality_db")
    assert (await wait_for(http, quality, "answered", "failed")).json()["status"] == "answered"
    plant = await start(http)
    assert (await wait_for(http, plant, "answered", "failed")).json()["status"] == "answered"
    await restrict(db, "admin", ["mills"])  # the admin on the share list can't see daily_production

    wrong_database = await replace_source(http, report, quality)
    hidden_from_a_viewer = await replace_source(http, report, plant)

    assert (wrong_database.status_code, wrong_database.json()) == (
        422,
        {"detail": "This dashboard uses PLANT_DB. Pin answers from the same database."},
    )
    assert hidden_from_a_viewer.status_code == 409
    assert hidden_from_a_viewer.json()["detail"].startswith("Admin can't see daily_production, so")
    assert (await count(db, SavedQuery), (await shown(http, dashboard))["status"]) == (1, "ok")


async def test_a_refreshing_report_keeps_its_source(api, db, service, dashboard, owner):
    """The refresh would end after the change, and put the old query's result under the new one."""
    report = await make_report(db, service, dashboard, owner, MILLS)
    http, cid = await answered(api, STAFF)
    report.status, report.refresh_started_at = "refreshing", datetime.now(UTC)
    await db.commit()

    refused = await replace_source(http, report, cid)
    after_refusal = await count(db, SavedQuery)
    report.refresh_started_at = datetime.now(UTC) - timedelta(minutes=11)  # its worker must have crashed
    await db.commit()
    allowed = await replace_source(http, report, cid)

    assert (refused.status_code, refused.json(), after_refusal) == (409, REFRESHING, 1)
    assert (allowed.status_code, allowed.json()["status"]) == (200, "ok")


async def test_these_need_a_signed_in_user(api, setup):
    http = await api()
    url = f"/reports/{uuid.uuid4()}"

    responses = [
        await http.post(f"{url}/approve"),
        await http.post(f"{url}/narrow"),
        await http.put(f"{url}/source", json={"conversation_id": str(uuid.uuid4()), "turn": 1}),
    ]

    assert [r.status_code for r in responses] == [401] * 3

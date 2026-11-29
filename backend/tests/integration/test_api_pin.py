"""Pinning: an answer or a saved query becomes a report on one of your dashboards.

Turns run on the real QueryService and the plant databases; only the model is scripted. A refused pin leaves
nothing behind: no report, and no saved query.
"""

import uuid

import pytest
from sqlalchemy import delete, func, select

from selectai.agent.store import ConversationStore
from selectai.appdb.accounts import create_user
from selectai.appdb.models import ConnectionAccess, Dashboard, QueryRun, Report, SavedQuery
from selectai.appdb.saved_queries import create_saved_query
from selectai.appdb.session import session_factory
from selectai.catalog.sync import sync_schema
from selectai.config import get_settings
from tests.fakes import FakeAnthropic, msg
from tests.fixtures.agent import NO_RESULT_ANSWER, QUESTION, SQL, answer_msg, tool_use
from tests.fixtures.answers import GOOD_ANSWER
from tests.fixtures.api import (
    ADMIN,
    OTHER,
    PASSWORD,
    STAFF,
    answer_with_last_result,
    login,
    sql_keys_in,
    start,
    wait_for,
)
from tests.fixtures.dashboards import make_dashboard, make_report, restrict, share_with, user_by_email
from tests.integration.test_api_saved_queries import add_edited_run, answered

pytestmark = pytest.mark.integration

COILS = "SELECT m.name, COUNT(*) AS coils FROM coils c JOIN mills m ON m.mill_id = c.mill_id GROUP BY m.name"
CHART = {**GOOD_ANSWER["chart"], "highlight": None}
KPI = {**CHART, "type": "kpi", "title": "Coils today"}
WRONG_DATABASE = {"detail": "This dashboard uses PLANT_DB. Pin answers from the same database."}


def turn(sql=SQL, answer=GOOD_ANSWER) -> list:
    return [msg(tool_use("t1", "run_sql", sql=sql), stop_reason="tool_use"), answer_with_last_result(answer)]


COILS_TURN = turn(COILS, {**GOOD_ANSWER, "chart": None, "tables_used": ["coils", "mills"]})


@pytest.fixture
async def dashboard(db, setup) -> Dashboard:
    """The admin's empty PLANT_DB dashboard."""
    return await make_dashboard(db, await user_by_email(db, ADMIN))


async def save_query(db, email, sql=COILS, connection_id="plant_db", chart=None) -> SavedQuery:
    owner = await user_by_email(db, email)
    return await create_saved_query(db, owner.id, connection_id, "Coils per mill?", sql, chart)


async def pin(http, dashboard, **body):
    return await http.post(f"/dashboards/{dashboard.id}/reports", json=body)


async def count(db, model) -> int:
    return await db.scalar(select(func.count()).select_from(model))


async def test_pinning_an_answer_keeps_its_result(api, db, dashboard):
    http, cid = await answered(api)

    r = await pin(http, dashboard, conversation_id=cid, turn=1)

    run = (await db.scalars(select(QueryRun))).one()
    assert r.status_code == 201
    body = r.json()
    assert body == {
        "id": body["id"],
        "name": "Actual tonnes per day",
        "chart_spec": CHART,
        "saved_chart_spec": CHART,
        "grid": {"x": 0, "y": 0, "w": 6, "h": 6},
        "refresh_mode": "with_dashboard",
        "status": "ok",
        "status_detail": None,
        "last_result_id": str(run.result_id),
        "last_refreshed_at": run.created_at.isoformat().replace("+00:00", "Z"),
        "insight": None,
        "source_question": QUESTION,
        "comment_count": 0,
        "sql": SQL,
    }
    assert (await http.get(f"/dashboards/{dashboard.id}")).json()["reports"] == [body]
    result = await http.get(f"/dashboards/{dashboard.id}/results/{run.result_id}")
    assert (result.status_code, result.json()["result_id"]) == (200, str(run.result_id))
    saved, report = (await db.scalars(select(SavedQuery))).one(), (await db.scalars(select(Report))).one()
    assert (saved.source_conversation_id, saved.source_turn) == (uuid.UUID(cid), 1)
    assert (report.saved_query_id, report.last_run_id) == (saved.id, run.id)


async def test_pinning_takes_what_the_owner_changed_on_the_answer(api, db, dashboard):
    http, cid = await answered(api)
    store = ConversationStore(session_factory(db.bind))
    await add_edited_run(db, store, cid, "SELECT mill_code FROM mills", [{"name": "mill_code", "type": "text"}])

    body = (await pin(http, dashboard, conversation_id=cid, turn=1)).json()

    edited = (await db.scalars(select(QueryRun).where(QueryRun.sql_hash == "h"))).one()
    assert (body["sql"], body["last_result_id"]) == (edited.sql, str(edited.result_id))
    # Select AI's chart doesn't fit the new columns, so the name comes from the question.
    assert (body["chart_spec"], body["name"]) == (None, QUESTION)


async def test_pinning_a_saved_query_waits_for_its_first_refresh(api, db, dashboard):
    saved = await save_query(db, ADMIN, chart=KPI)
    http = await api()
    await login(http, ADMIN)

    r = await pin(http, dashboard, saved_query_id=str(saved.id), name=" Coils ", refresh_mode="manual")

    assert r.status_code == 201
    body = r.json()
    assert (body["name"], body["refresh_mode"], body["status"]) == ("Coils", "manual", "new")
    assert (body["chart_spec"], body["grid"]) == (KPI, {"x": 0, "y": 0, "w": 3, "h": 2})
    assert (body["last_result_id"], body["last_refreshed_at"]) == (None, None)
    assert await db.scalar(select(Report.saved_query_id)) == saved.id
    assert await count(db, SavedQuery) == 1


async def test_a_report_goes_next_to_the_ones_already_there(api, db, dashboard):
    http = await api()
    await login(http, ADMIN)
    tile, chart = await save_query(db, ADMIN, chart=KPI), await save_query(db, ADMIN)

    grids = [(await pin(http, dashboard, saved_query_id=str(q.id))).json()["grid"] for q in (tile, tile, chart, chart)]

    assert grids == [
        {"x": 0, "y": 0, "w": 3, "h": 2},
        {"x": 3, "y": 0, "w": 3, "h": 2},
        {"x": 6, "y": 0, "w": 6, "h": 6},
        {"x": 0, "y": 2, "w": 6, "h": 6},
    ]


async def test_a_long_question_or_chart_title_is_cut_to_a_name(api, db, dashboard):
    http = await api()
    await login(http, ADMIN)
    question = await save_query(db, ADMIN)
    question.question = "q" * 100
    title = await save_query(db, ADMIN, chart={**CHART, "title": "t" * 100})
    untitled = await save_query(db, ADMIN, chart={**CHART, "title": ""})
    await db.commit()

    names = [(await pin(http, dashboard, saved_query_id=str(q.id))).json()["name"] for q in (question, title, untitled)]

    assert names == ["q" * 80, "t" * 80, "Coils per mill?"]


async def test_only_your_own_queries_and_answers_can_be_pinned(api, db, dashboard):
    http, cid = await answered(api, OTHER)
    saved = await save_query(db, OTHER)
    await login(http, ADMIN)

    responses = [
        await pin(http, dashboard, saved_query_id=str(saved.id)),
        await pin(http, dashboard, saved_query_id=str(uuid.uuid4())),
        await pin(http, dashboard, conversation_id=cid, turn=1),
    ]

    assert [(r.status_code, r.json()["detail"]) for r in responses] == [
        (404, "Saved query not found."),
        (404, "Saved query not found."),
        (404, "Conversation not found."),
    ]
    assert (await count(db, Report), await count(db, SavedQuery)) == (0, 1)


async def test_an_answer_without_a_query_cant_be_pinned(api, db, dashboard):
    http, cid = await answered(api, script=[answer_msg(NO_RESULT_ANSWER)])

    no_query = await pin(http, dashboard, conversation_id=cid, turn=1)
    no_turn = await pin(http, dashboard, conversation_id=cid, turn=2)

    assert (no_query.status_code, no_query.json()) == (409, {"detail": "This answer has no query to save."})
    assert (no_turn.status_code, no_turn.json()) == (404, {"detail": "Answer not found."})


async def test_only_the_owner_pins(api, db, dashboard):
    await share_with(db, dashboard, await user_by_email(db, STAFF))
    http, cid = await answered(api, STAFF)
    saved = await save_query(db, STAFF)

    as_viewer = [
        await pin(http, dashboard, conversation_id=cid, turn=1),
        await pin(http, dashboard, saved_query_id=str(saved.id)),
    ]
    await login(http, OTHER)
    as_stranger = await pin(http, dashboard, saved_query_id=str(saved.id))

    assert [(r.status_code, r.json()["detail"]) for r in as_viewer] == [
        (403, "Only the dashboard owner can change it.")
    ] * 2
    assert (as_stranger.status_code, as_stranger.json()) == (404, {"detail": "Dashboard not found."})
    assert (await count(db, Report), await count(db, SavedQuery)) == (0, 1)


async def test_a_report_must_use_the_dashboards_database(api, db, dashboard):
    await sync_schema(db, "quality_db", get_settings().quality_db_ro_url)
    script = turn("SELECT COUNT(*) AS inspections FROM inspections", {**GOOD_ANSWER, "chart": None})
    http = await api(FakeAnthropic(script))
    await login(http, ADMIN)
    cid = await start(http, "How many inspections?", "quality_db")
    assert (await wait_for(http, cid, "answered", "failed")).json()["status"] == "answered"
    saved = await save_query(db, ADMIN, "SELECT COUNT(*) FROM inspections", "quality_db")

    responses = [
        await pin(http, dashboard, conversation_id=cid, turn=1),
        await pin(http, dashboard, saved_query_id=str(saved.id)),
    ]

    assert [(r.status_code, r.json()) for r in responses] == [(422, WRONG_DATABASE)] * 2
    assert (await count(db, Report), await count(db, SavedQuery)) == (0, 1)


async def test_a_shared_dashboard_takes_only_what_its_members_can_see(api, db, dashboard):
    await create_user(db, "pat@local.test", "Pat Lee", "staff", PASSWORD)
    members = [await user_by_email(db, email) for email in (STAFF, OTHER, "pat@local.test")]
    await share_with(db, dashboard, *members)
    await restrict(db, "staff", ["mills", "downtime_events"])
    http, cid = await answered(api, script=COILS_TURN)
    mills = await save_query(db, ADMIN, "SELECT name FROM mills")

    refused = await pin(http, dashboard, conversation_id=cid, turn=1)
    after_refusal = await count(db, Report), await count(db, SavedQuery)
    allowed = await pin(http, dashboard, saved_query_id=str(mills.id))
    await db.execute(delete(ConnectionAccess).where(ConnectionAccess.role == "staff"))
    await db.commit()
    no_access = await pin(http, dashboard, saved_query_id=str(mills.id))

    # Pat Lee and Staff can't see coils. Pat comes first by name.
    message = "Pat Lee can't see {}, so this report can't go on a dashboard shared with them."
    assert (refused.status_code, refused.json()["detail"]) == (409, message.format("coils"))
    assert after_refusal == (0, 1)
    assert allowed.status_code == 201
    assert (no_access.status_code, no_access.json()["detail"]) == (409, message.format("mills"))


async def test_the_refusal_names_the_first_hidden_table(api, db, dashboard):
    await share_with(db, dashboard, await user_by_email(db, STAFF))
    await restrict(db, "staff", ["mills"])
    saved = await save_query(
        db, ADMIN, "SELECT COUNT(*) FROM mills, steel_grades, downtime_events d WHERE d.mill_id = mills.mill_id"
    )
    http = await api()
    await login(http, ADMIN)

    r = await pin(http, dashboard, saved_query_id=str(saved.id))

    assert r.json()["detail"].startswith("Staff can't see downtime_events, so")


async def test_an_owner_cant_pin_what_they_may_no_longer_see(api, db, service, dashboard):
    # The report would close the whole dashboard to them.
    await make_report(db, service, dashboard, await user_by_email(db, ADMIN), "SELECT name FROM mills")
    http, cid = await answered(api, script=COILS_TURN)
    await restrict(db, "admin", ["mills"])

    r = await pin(http, dashboard, conversation_id=cid, turn=1)

    assert (r.status_code, r.json()) == (403, {"detail": "You don't have access to the data in this report."})
    assert (await http.get(f"/dashboards/{dashboard.id}")).status_code == 200
    assert (await count(db, Report), await count(db, SavedQuery)) == (1, 1)


async def test_saved_sql_that_no_longer_passes_the_checks_isnt_pinned(api, db, dashboard):
    saved = await save_query(db, ADMIN, "DELETE FROM mills")
    http = await api()
    await login(http, ADMIN)

    r = await pin(http, dashboard, saved_query_id=str(saved.id))

    assert (r.status_code, await count(db, Report)) == (422, 0)
    assert r.json()["detail"].startswith("Only SELECT queries are allowed")


async def test_staff_never_get_the_sql_of_their_report(api, db, setup):
    mine = await make_dashboard(db, await user_by_email(db, STAFF))
    http, cid = await answered(api, STAFF)

    r = await pin(http, mine, conversation_id=cid, turn=1)

    assert r.status_code == 201
    assert sql_keys_in(r.json()) == []
    assert "SELECT" not in r.text


async def test_a_pin_names_one_source(api, db, dashboard):
    saved = {"saved_query_id": str((await save_query(db, ADMIN)).id)}
    answer = {"conversation_id": str(uuid.uuid4()), "turn": 1}
    http = await api()
    await login(http, ADMIN)

    bodies = [
        {},
        {**saved, **answer},
        {**saved, "turn": 1},
        {"conversation_id": answer["conversation_id"]},
        {"turn": 1},
        {**saved, "name": " "},
        {**saved, "name": "x" * 81},
        {**saved, "refresh_mode": "sometimes"},
    ]
    responses = [await pin(http, dashboard, **body) for body in bodies]

    assert [r.status_code for r in responses] == [422] * len(bodies)
    assert await count(db, Report) == 0


async def test_a_saved_query_on_a_dashboard_cant_be_deleted(api, db, dashboard):
    saved = await save_query(db, ADMIN)
    http = await api()
    await login(http, ADMIN)
    await pin(http, dashboard, saved_query_id=str(saved.id))

    refused = await http.delete(f"/saved-queries/{saved.id}")
    still_there = await http.get(f"/saved-queries/{saved.id}")
    await http.delete(f"/dashboards/{dashboard.id}")
    deleted = await http.delete(f"/saved-queries/{saved.id}")

    assert (refused.status_code, refused.json()) == (
        409,
        {"detail": "This query is on a dashboard. Remove the report first."},
    )
    assert (still_there.status_code, deleted.status_code) == (200, 204)


async def test_pinning_needs_a_signed_in_user(api, setup):
    http = await api()

    r = await http.post(f"/dashboards/{uuid.uuid4()}/reports", json={"saved_query_id": str(uuid.uuid4())})

    assert r.status_code == 401

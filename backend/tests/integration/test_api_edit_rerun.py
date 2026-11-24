"""An admin edits an answer's SQL and runs it: the result replaces the answer's, until they go back.

Turns and edits run on the real QueryService and PLANT_DB; only the model is scripted.
"""

import asyncio
import uuid

import pytest
from sqlalchemy import func, select

from selectai.agent.store import ConversationStore
from selectai.appdb.models import QueryRun
from selectai.connections.registry import set_scan_limit
from tests.fakes import FakeAnthropic, msg
from tests.fixtures.agent import SQL, tool_use
from tests.fixtures.answers import GOOD_ANSWER
from tests.fixtures.api import (
    ADMIN,
    CLARIFY,
    OTHER,
    STAFF,
    answer_with_last_result,
    login,
    poll_run,
    start,
    wait_for,
)

pytestmark = pytest.mark.integration

TURN = [msg(tool_use("t1", "run_sql", sql=SQL), stop_reason="tool_use"), answer_with_last_result(GOOD_ANSWER)]
MILLS = "SELECT mill_code, name FROM mills"
COUNT_EVENTS = "SELECT COUNT(*) AS events FROM coil_events"  # 138,240 rows scanned
BAR = {**GOOD_ANSWER["chart"], "type": "bar"}  # names prod_date and actual_tonnes


async def answered(api, email=ADMIN, script=TURN) -> tuple:
    """The user's client and their conversation, once turn 1 has its answer."""
    http = await api(FakeAnthropic([*script]))
    await login(http, email)
    cid = await start(http)
    body = (await wait_for(http, cid, "answered", "failed")).json()
    assert body["status"] == "answered", body["error"]
    return http, cid


def edit(cid, sql, turn=1, connection_id="plant_db") -> dict:
    return {"connection_id": connection_id, "sql": sql, "conversation_id": cid, "turn": turn}


async def overrides_of(http, cid) -> dict:
    return (await http.get(f"/conversations/{cid}")).json()["overrides"]


async def test_an_edit_replaces_the_answers_result(api, setup):
    http, cid = await answered(api)

    r = await http.post("/queries/run", json=edit(cid, MILLS))

    assert r.status_code == 200
    view = r.json()
    assert (view["status"], view["rows_returned"]) == ("ok", 4)
    assert await overrides_of(http, cid) == {"1": {"result_id": view["result_id"], "sql": MILLS, "sql_edited": True}}
    result = (await http.get(f"/results/{view['result_id']}")).json()
    assert [c["name"] for c in result["columns"]] == ["mill_code", "name"]


async def test_a_saved_chart_stays_only_while_it_fits(api, setup):
    http, cid = await answered(api)
    await http.put(f"/conversations/{cid}/turns/1/chart", json=BAR)

    await http.post("/queries/run", json=edit(cid, SQL + " DESC"))
    same_columns = (await overrides_of(http, cid))["1"]
    await http.post("/queries/run", json=edit(cid, MILLS))
    other_columns = (await overrides_of(http, cid))["1"]

    assert (same_columns["chart"], same_columns["sql"]) == (BAR, SQL + " DESC")
    assert "chart" not in other_columns
    assert other_columns["sql"] == MILLS


@pytest.mark.parametrize(
    ("sql", "status"),
    [("DELETE FROM mills", "rejected"), ("SELECT 1 / (mill_id - mill_id) AS x FROM mills", "error")],
)
async def test_an_edit_that_doesnt_run_changes_nothing(api, setup, sql, status):
    http, cid = await answered(api)
    await http.put(f"/conversations/{cid}/turns/1/chart", json=BAR)
    await http.post("/queries/run", json=edit(cid, SQL + " DESC"))
    before = await overrides_of(http, cid)

    r = await http.post("/queries/run", json=edit(cid, sql))

    assert (r.status_code, r.json()["status"], r.json()["result_id"]) == (200, status, None)
    assert r.json()["reason"]
    assert await overrides_of(http, cid) == before


async def test_a_large_edit_applies_after_the_go_ahead(api, db, setup, monkeypatch):
    http, cid = await answered(api)
    await set_scan_limit(db, "admin", "plant_db", 100_000)
    save_sql_edit = ConversationStore.save_sql_edit

    async def save_slowly(*args):  # the run's row says ok well before the answer has the new result
        await asyncio.sleep(0.5)
        await save_sql_edit(*args)

    monkeypatch.setattr(ConversationStore, "save_sql_edit", save_slowly)

    asked = await http.post("/queries/run", json=edit(cid, COUNT_EVENTS))
    not_yet = await overrides_of(http, cid)
    approved = await http.post("/queries/approve", json=edit(cid, COUNT_EVENTS))
    done = await poll_run(http, approved.json()["run_id"])

    assert (asked.json()["status"], asked.json()["approval"]["tables"]) == ("needs_approval", ["coil_events"])
    assert not_yet == {}
    assert approved.status_code == 202
    assert (done["status"], done["rows_returned"]) == ("ok", 1)
    assert await overrides_of(http, cid) == {
        "1": {"result_id": done["result_id"], "sql": COUNT_EVENTS, "sql_edited": True}
    }


async def test_going_back_to_select_ais_sql(api, setup):
    http, cid = await answered(api)
    await http.post("/queries/run", json=edit(cid, SQL + " DESC"))
    await http.put(f"/conversations/{cid}/turns/1/chart", json=BAR)

    r = await http.delete(f"/conversations/{cid}/turns/1/result")

    assert r.status_code == 204
    assert await overrides_of(http, cid) == {"1": {}}
    assert (await http.delete(f"/conversations/{cid}/turns/2/result")).status_code == 404
    await login(http, OTHER)
    assert (await http.delete(f"/conversations/{cid}/turns/1/result")).status_code == 404


async def test_a_share_link_shows_the_edited_result(api, setup):
    http, cid = await answered(api)
    result_id = (await http.post("/queries/run", json=edit(cid, MILLS))).json()["result_id"]
    token = (await http.post(f"/conversations/{cid}/share")).json()["token"]
    await login(http, STAFF)

    shared = await http.get(f"/shared/{token}")
    result = await http.get(f"/shared/{token}/results/{result_id}")

    turn = shared.json()["turns"][0]
    assert (turn["result_id"], turn["sql_edited"]) == (result_id, True)
    assert "SELECT" not in shared.text
    assert (result.status_code, len(result.json()["rows"])) == (200, 4)


async def test_an_edited_answer_is_shared_without_select_ais_highlight(api, setup):
    """Its note was written for the other result. The highlight of a chart the owner saved stays."""
    http, cid = await answered(api)
    token = (await http.post(f"/conversations/{cid}/share")).json()["token"]

    async def shared_chart() -> dict:
        return (await http.get(f"/shared/{token}")).json()["turns"][0]["chart"]

    before = await shared_chart()
    await http.post("/queries/run", json=edit(cid, SQL + " DESC"))
    edited = await shared_chart()
    await http.put(f"/conversations/{cid}/turns/1/chart", json=BAR)

    assert before == GOOD_ANSWER["chart"]
    assert edited == {**GOOD_ANSWER["chart"], "highlight": None}
    assert await shared_chart() == BAR


@pytest.mark.parametrize("path", ["/queries/run", "/queries/approve"])
async def test_staff_cant_send_sql(api, db, setup, path):
    http, cid = await answered(api, STAFF)
    runs = await db.scalar(select(func.count()).select_from(QueryRun))

    on_answer = await http.post(path, json=edit(cid, MILLS))
    alone = await http.post(path, json={"connection_id": "plant_db", "sql": MILLS})

    for r in (on_answer, alone):
        assert (r.status_code, r.json()) == (403, {"detail": "Only admins can do this."})
    assert await overrides_of(http, cid) == {}
    assert await db.scalar(select(func.count()).select_from(QueryRun)) == runs


@pytest.mark.parametrize("path", ["/queries/run", "/queries/approve"])
async def test_an_edit_needs_your_own_answer_on_its_own_database(api, db, setup, path):
    http, cid = await answered(api, script=[*TURN, CLARIFY])
    await http.post(f"/conversations/{cid}/messages", json={"question": "And our scrap?"})
    await wait_for(http, cid, "awaiting_clarification", "failed")
    runs = await db.scalar(select(func.count()).select_from(QueryRun))

    no_answer = await http.post(path, json=edit(cid, MILLS, turn=2))
    other_database = await http.post(path, json=edit(cid, MILLS, connection_id="quality_db"))
    no_turn = await http.post(path, json=edit(cid, MILLS, turn=None))
    no_conversation = await http.post(path, json=edit(None, MILLS))
    await login(http, OTHER)
    not_theirs = await http.post(path, json=edit(cid, MILLS))

    assert (no_answer.status_code, no_answer.json()) == (404, {"detail": "Answer not found."})
    assert other_database.status_code == 422
    assert other_database.json() == {"detail": "A conversation stays on one database."}
    assert (no_turn.status_code, no_conversation.status_code) == (422, 422)
    assert (not_theirs.status_code, not_theirs.json()) == (404, {"detail": "Conversation not found."})
    assert await db.scalar(select(func.count()).select_from(QueryRun)) == runs


async def test_an_admin_can_run_sql_without_a_conversation(api, db, setup):
    http = await api()
    await login(http, ADMIN)
    body = {"connection_id": "plant_db", "sql": MILLS}

    ran = await http.post("/queries/run", json=body)
    approved = await http.post("/queries/approve", json=body)
    unknown = await http.post("/queries/run", json={**body, "connection_id": "nope"})

    assert ran.json()["status"] == "ok"
    assert (await poll_run(http, approved.json()["run_id"]))["status"] == "ok"
    assert (unknown.status_code, unknown.json()) == (404, {"detail": "That database isn't available."})
    run = await db.scalar(select(QueryRun).where(QueryRun.result_id == uuid.UUID(ran.json()["result_id"])))
    assert (run.conversation_id, run.sql) == (None, MILLS)


async def test_edits_need_a_signed_in_user(api, setup):
    http = await api()
    body = {"connection_id": "plant_db", "sql": MILLS}

    responses = [
        await http.post("/queries/run", json=body),
        await http.post("/queries/approve", json=body),
        await http.delete(f"/conversations/{uuid.uuid4()}/turns/1/result"),
    ]

    assert [r.status_code for r in responses] == [401, 401, 401]

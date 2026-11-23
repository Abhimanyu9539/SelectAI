"""Saved queries: save an answer's query, then list, read, change and delete it. Each user sees only their own.

Turns run on the real QueryService and PLANT_DB; only the model is scripted.
"""

import asyncio
import uuid

import pytest
from sqlalchemy import delete, select

from selectai.agent.store import ConversationStore
from selectai.appdb.models import QueryRun, SavedQuery
from selectai.appdb.session import session_factory
from tests.fakes import FakeAnthropic, msg
from tests.fixtures.agent import NO_RESULT_ANSWER, QUESTION, SQL, answer_msg, tool_use
from tests.fixtures.answers import GOOD_ANSWER
from tests.fixtures.api import (
    ADMIN,
    CLARIFY,
    OTHER,
    STAFF,
    answer_with_last_result,
    login,
    sql_keys_in,
    start,
    wait_for,
)

pytestmark = pytest.mark.integration

NOTHING_TO_SAVE = {"detail": "This answer has no query to save."}
NOT_FOUND = {"detail": "Saved query not found."}
TURN = [msg(tool_use("t1", "run_sql", sql=SQL), stop_reason="tool_use"), answer_with_last_result(GOOD_ANSWER)]
MILLS_SQL = "SELECT mill_code, name FROM mills"
BAR = {**GOOD_ANSWER["chart"], "type": "bar"}


@pytest.fixture
def store(db) -> ConversationStore:
    return ConversationStore(session_factory(db.bind))


async def answered(api, email=ADMIN, script=TURN) -> tuple:
    """The user's client and their conversation, once turn 1 has its answer."""
    http = await api(FakeAnthropic([*script]))
    await login(http, email)
    cid = await start(http)
    body = (await wait_for(http, cid, "answered", "failed")).json()
    assert body["status"] == "answered", body["error"]
    return http, cid


async def save(http, cid, turn=1) -> dict:
    r = await http.post("/saved-queries", json={"conversation_id": cid, "turn": turn})
    assert r.status_code == 201, r.text
    return r.json()


async def add_edited_run(db, store, cid, sql, columns) -> None:
    """Give turn 1 the result of an edited query, as running edited SQL does."""
    conversation = await store.get(uuid.UUID(cid))
    result_id = uuid.uuid4()
    db.add(
        QueryRun(
            conversation_id=conversation.id,
            user_id=conversation.user_id,
            connection_id="plant_db",
            sql=sql,
            sql_hash="h",
            status="ok",
            result_id=result_id,
            result_columns=columns,
        )
    )
    await db.commit()
    await store.set_override(conversation.id, 1, "result_id", str(result_id))


async def test_an_admin_saves_an_answer_with_its_sql(api, db, setup):
    http, cid = await answered(api)

    r = await http.post("/saved-queries", json={"conversation_id": cid, "turn": 1})

    assert r.status_code == 201
    body = r.json()
    run_sql = await db.scalar(select(QueryRun.sql).where(QueryRun.conversation_id == uuid.UUID(cid)))
    assert run_sql == SQL
    assert body == {
        "id": body["id"],
        "connection_id": "plant_db",
        "question": QUESTION,
        "sql": SQL,
        "chart_spec": {**GOOD_ANSWER["chart"], "highlight": None},
        "created_at": body["created_at"],
        "updated_at": body["created_at"],
    }
    assert (await http.get(f"/saved-queries/{body['id']}")).json() == body


async def test_staff_never_get_the_sql_of_their_saved_query(api, db, setup):
    http, cid = await answered(api, STAFF)

    created = await http.post("/saved-queries", json={"conversation_id": cid, "turn": 1})

    id = created.json()["id"]
    responses = [
        created,
        await http.get(f"/saved-queries/{id}"),
        await http.get("/saved-queries"),
        await http.patch(f"/saved-queries/{id}", json={"question": "Mill 3 output"}),
    ]
    assert [r.status_code for r in responses] == [201, 200, 200, 200]
    for r in responses:
        assert sql_keys_in(r.json()) == []
        assert "SELECT" not in r.text
    assert await db.scalar(select(SavedQuery.sql)) == SQL


async def test_saving_takes_what_the_owner_changed_on_the_answer(api, db, setup, store):
    http, cid = await answered(api)
    await http.put(f"/conversations/{cid}/turns/1/chart", json=BAR)
    edited = SQL.replace("ORDER BY", "WHERE mill_id = 3 ORDER BY")
    columns = [{"name": "prod_date", "type": "date"}, {"name": "actual_tonnes", "type": "number"}]
    await add_edited_run(db, store, cid, edited, columns)

    saved = await save(http, cid)

    assert (saved["sql"], saved["chart_spec"]) == (edited, {**BAR, "highlight": None})


async def test_a_chart_that_no_longer_fits_the_result_isnt_saved(api, db, setup, store):
    http, cid = await answered(api)
    await add_edited_run(db, store, cid, MILLS_SQL, [{"name": "mill_code", "type": "text"}])

    saved = await save(http, cid)

    assert (saved["sql"], saved["chart_spec"]) == (MILLS_SQL, None)


async def test_an_answer_without_a_query_cant_be_saved(api, db, setup):
    http, cid = await answered(api, script=[answer_msg(NO_RESULT_ANSWER), *TURN])
    without_result = await http.post("/saved-queries", json={"conversation_id": cid, "turn": 1})

    # A run is purged after 30 days, while its conversation stays if it is still used.
    await http.post(f"/conversations/{cid}/messages", json={"question": QUESTION})
    await wait_for(http, cid, "answered", "failed")
    await db.execute(delete(QueryRun))
    await db.commit()
    purged = await http.post("/saved-queries", json={"conversation_id": cid, "turn": 2})

    assert (without_result.status_code, without_result.json()) == (409, NOTHING_TO_SAVE)
    assert (purged.status_code, purged.json()) == (409, NOTHING_TO_SAVE)
    assert (await http.get("/saved-queries")).json() == []


async def test_only_an_answered_turn_of_your_own_can_be_saved(api, setup):
    http, cid = await answered(api, script=[*TURN, CLARIFY])
    await http.post(f"/conversations/{cid}/messages", json={"question": "And our scrap?"})
    await wait_for(http, cid, "awaiting_clarification", "failed")

    for turn in (2, 9):  # still waiting for a reply, and never asked
        r = await http.post("/saved-queries", json={"conversation_id": cid, "turn": turn})
        assert (r.status_code, r.json()) == (404, {"detail": "Answer not found."})

    await login(http, OTHER)
    r = await http.post("/saved-queries", json={"conversation_id": cid, "turn": 1})
    assert (r.status_code, r.json()) == (404, {"detail": "Conversation not found."})


async def test_the_list_has_only_your_own_newest_change_first(api, db, setup):
    http, cid = await answered(api, script=[*TURN, *TURN])
    first, second = await save(http, cid), await save(http, cid)
    mine = (await http.get("/saved-queries")).json()
    assert [q["id"] for q in mine] == [second["id"], first["id"]]

    await http.patch(f"/saved-queries/{first['id']}", json={"question": "Changed last"})

    mine = (await http.get("/saved-queries")).json()
    assert [q["id"] for q in mine] == [first["id"], second["id"]]
    on_plant = await http.get("/saved-queries", params={"connection_id": "plant_db"})
    on_quality = await http.get("/saved-queries", params={"connection_id": "quality_db"})
    assert (len(on_plant.json()), on_quality.json()) == (2, [])
    await login(http, OTHER)
    assert (await http.get("/saved-queries")).json() == []


async def test_another_users_saved_query_gives_404(api, setup):
    http, cid = await answered(api)
    saved = await save(http, cid)
    url = f"/saved-queries/{saved['id']}"

    await login(http, OTHER)
    responses = [await http.get(url), await http.patch(url, json={"question": "Mine now"}), await http.delete(url)]

    assert [(r.status_code, r.json()) for r in responses] == [(404, NOT_FOUND)] * 3
    await login(http, ADMIN)
    assert (await http.get(url)).json() == saved


async def test_staff_cant_change_the_sql(api, db, setup):
    http, cid = await answered(api, STAFF)
    saved = await save(http, cid)

    r = await http.patch(f"/saved-queries/{saved['id']}", json={"question": "New", "sql": MILLS_SQL})

    assert (r.status_code, r.json()) == (403, {"detail": "Only admins can edit SQL."})
    assert (await db.execute(select(SavedQuery.question, SavedQuery.sql))).one() == (QUESTION, SQL)


async def test_an_admin_changes_the_sql_only_to_a_valid_select(api, setup):
    http, cid = await answered(api)
    url = f"/saved-queries/{(await save(http, cid))['id']}"

    refused = await http.patch(url, json={"sql": "DELETE FROM mills"})
    after_refusal = (await http.get(url)).json()["sql"]
    changed = await http.patch(url, json={"sql": MILLS_SQL})

    assert refused.status_code == 422
    assert refused.json()["detail"].startswith("Only SELECT queries are allowed")
    assert after_refusal == SQL
    assert (changed.status_code, changed.json()["sql"]) == (200, MILLS_SQL)


async def test_a_change_leaves_the_other_fields_alone(api, setup):
    http, cid = await answered(api)
    saved = await save(http, cid)
    url = f"/saved-queries/{saved['id']}"

    renamed = (await http.patch(url, json={"question": "  Mill 3 output  "})).json()
    charted = (await http.patch(url, json={"chart_spec": BAR})).json()
    no_chart = (await http.patch(url, json={"chart_spec": None})).json()

    assert renamed == {**saved, "question": "Mill 3 output", "updated_at": renamed["updated_at"]}
    assert renamed["updated_at"] > saved["updated_at"]
    assert charted == {**renamed, "chart_spec": BAR, "updated_at": charted["updated_at"]}
    assert no_chart["chart_spec"] is None


@pytest.mark.parametrize(
    "body", [{"question": " "}, {"question": None}, {"sql": None}, {"chart_spec": {"type": "pie"}}]
)
async def test_a_change_that_makes_no_sense_gives_422(api, setup, body):
    http, cid = await answered(api)
    saved = await save(http, cid)

    r = await http.patch(f"/saved-queries/{saved['id']}", json=body)

    assert r.status_code == 422
    assert (await http.get(f"/saved-queries/{saved['id']}")).json() == saved


async def test_delete(api, setup):
    http, cid = await answered(api)
    url = f"/saved-queries/{(await save(http, cid))['id']}"

    r = await http.delete(url)

    assert r.status_code == 204
    assert (await http.get(url)).status_code == 404


async def test_saved_queries_need_a_signed_in_user(api, setup):
    http = await api()
    url = f"/saved-queries/{uuid.uuid4()}"
    body = {"conversation_id": str(uuid.uuid4()), "turn": 1}

    responses = await asyncio.gather(
        http.post("/saved-queries", json=body), http.get("/saved-queries"), http.get(url), http.delete(url)
    )

    assert {r.status_code for r in responses} == {401}

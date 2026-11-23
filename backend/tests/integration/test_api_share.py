"""A share link: the owner turns it on and off, and signed-in users read the answers their own access covers.

Turns run on the real QueryService and PLANT_DB; only the model is scripted.
"""

import asyncio
import csv
import io
import uuid

import pytest
from sqlalchemy import delete, update

from selectai.agent.store import ConversationStore
from selectai.appdb.models import ConnectionAccess, QueryRun
from selectai.appdb.session import session_factory
from tests.fakes import FakeAnthropic, msg
from tests.fixtures.agent import QUESTION, SQL, tool_use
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

GONE = {"detail": "This link was turned off or doesn't exist."}
REFUSED = {"detail": "You don't have access to the data in this answer."}
DOWNTIME_SQL = "SELECT mill_id, COUNT(*) AS stops FROM downtime_events GROUP BY mill_id ORDER BY mill_id"
DOWNTIME_ANSWER = {**GOOD_ANSWER, "title": "Stops by mill", "chart": None, "tables_used": ["downtime_events"]}
BAR = {**GOOD_ANSWER["chart"], "type": "bar"}


@pytest.fixture
def store(db) -> ConversationStore:
    return ConversationStore(session_factory(db.bind))


def turn_script(sql=SQL, answer=GOOD_ANSWER) -> list:
    return [msg(tool_use("t1", "run_sql", sql=sql), stop_reason="tool_use"), answer_with_last_result(answer)]


async def answered(http, question=QUESTION) -> tuple[str, str]:
    """A new conversation of the signed-in user, once turn 1 has its answer: its id and the answer's result_id."""
    cid = await start(http, question)
    body = (await wait_for(http, cid, "answered", "failed")).json()
    assert body["status"] == "answered", body["error"]
    return cid, body["events"][-1]["payload"]["result_id"]


async def shared(api, *script) -> tuple:
    """The admin's client, a shared conversation, its result_id and its token."""
    http = await api(FakeAnthropic([*(script or turn_script())]))
    await login(http, ADMIN)
    cid, result_id = await answered(http)
    r = await http.post(f"/conversations/{cid}/share")
    assert r.status_code == 200, r.text
    return http, cid, result_id, r.json()["token"]


async def view_and_result(http, token, result_id) -> list[tuple[int, dict]]:
    """The status and body of the two endpoints a link opens."""
    responses = [await http.get(f"/shared/{token}"), await http.get(f"/shared/{token}/results/{result_id}")]
    return [(r.status_code, r.json()) for r in responses]


async def restrict_staff(db, **values) -> None:
    await db.execute(
        update(ConnectionAccess)
        .where(ConnectionAccess.role == "staff", ConnectionAccess.connection_id == "plant_db")
        .values(**values)
    )
    await db.commit()


async def test_a_link_needs_a_signed_in_user(api, setup):
    http = await api()

    assert (await http.get("/shared/x")).status_code == 401
    assert (await http.get(f"/shared/x/results/{uuid.uuid4()}")).status_code == 401


async def test_staff_see_the_shared_answer_without_sql(api, setup):
    http, _, result_id, token = await shared(api)
    await login(http, STAFF)

    r = await http.get(f"/shared/{token}")

    assert r.status_code == 200
    body = r.json()
    query = body["turns"][0].pop("query")
    assert body == {
        "title": GOOD_ANSWER["title"],
        "connection_name": "PLANT_DB",
        "owner_name": "Admin",
        "turns": [
            {
                "turn": 1,
                "question": QUESTION,
                "answer": GOOD_ANSWER["answer"],
                "result_id": result_id,
                "chart": GOOD_ANSWER["chart"],
                "sql_edited": False,
            }
        ],
    }
    assert set(query) == {"rows_scanned_estimate", "rows_returned", "truncated", "duration_s"}
    assert sql_keys_in(r.json()) == []
    assert "SELECT" not in r.text


async def test_an_admin_viewer_sees_the_sql(api, setup):
    http, _, _, token = await shared(api)
    await login(http, OTHER)

    r = await http.get(f"/shared/{token}")

    assert r.json()["turns"][0]["query"]["sql"] == SQL


async def test_the_result_can_be_read_and_downloaded(api, setup):
    http, _, result_id, token = await shared(api)
    own = (await http.get(f"/results/{result_id}")).json()
    await login(http, STAFF)

    as_json = await http.get(f"/shared/{token}/results/{result_id}")
    as_csv = await http.get(f"/shared/{token}/results/{result_id}", params={"format": "csv"})

    assert (as_json.status_code, as_json.json()) == (200, own)
    assert len(own["rows"]) > 0
    assert as_csv.headers["content-type"] == "text/csv; charset=utf-8"
    rows = list(csv.reader(io.StringIO(as_csv.content.decode("utf-8-sig"), newline="")))
    assert rows[0] == ["prod_date", "actual_tonnes"]
    assert len(rows) == len(own["rows"]) + 1


async def test_sharing_again_gives_the_same_link(api, setup, store):
    http, cid, _, token = await shared(api)
    before = (await store.get(uuid.UUID(cid))).updated_at

    again = await http.post(f"/conversations/{cid}/share")

    assert again.json() == {"token": token, "path": f"/s/{token}"}
    assert len(token) == 22
    # Sharing isn't a new answer: it doesn't move the conversation up in History or keep it from the purge.
    assert (await store.get(uuid.UUID(cid))).updated_at == before


async def test_sharing_twice_at_once_gives_one_link(api, setup):
    http = await api(FakeAnthropic(turn_script()))
    await login(http, ADMIN)
    cid, _ = await answered(http)

    replies = await asyncio.gather(*[http.post(f"/conversations/{cid}/share") for _ in range(4)])

    assert len({r.json()["token"] for r in replies}) == 1
    assert (await http.get(f"/shared/{replies[0].json()['token']}")).status_code == 200


async def test_a_link_that_was_turned_off_is_gone(api, setup):
    http, cid, result_id, token = await shared(api)

    off = await http.delete(f"/conversations/{cid}/share")

    assert off.status_code == 204
    assert await view_and_result(http, token, result_id) == [(404, GONE), (404, GONE)]
    new_token = (await http.post(f"/conversations/{cid}/share")).json()["token"]
    assert new_token != token
    assert (await http.get(f"/shared/{token}")).status_code == 404
    assert (await http.get(f"/shared/{new_token}")).status_code == 200


async def test_a_link_opens_only_its_own_results(api, setup):
    http, _, _, token = await shared(api, *turn_script(), *turn_script())
    _, other_result = await answered(http, "The same again, in another conversation?")

    r = await http.get(f"/shared/{token}/results/{other_result}")

    assert r.status_code == 404
    assert (await http.get(f"/results/{other_result}")).status_code == 200  # it's there, for its owner


async def test_a_viewer_without_the_answers_tables_is_refused(api, db, setup):
    http, _, result_id, token = await shared(api, *turn_script(DOWNTIME_SQL, DOWNTIME_ANSWER))
    await login(http, STAFF)
    assert [status for status, _ in await view_and_result(http, token, result_id)] == [200, 200]

    await restrict_staff(db, allowed_tables=["mills"])

    assert await view_and_result(http, token, result_id) == [(403, REFUSED), (403, REFUSED)]


async def test_a_viewer_with_a_hidden_column_or_no_access_is_refused(api, db, setup):
    http, _, result_id, token = await shared(api, *turn_script(DOWNTIME_SQL, DOWNTIME_ANSWER))
    await login(http, STAFF)

    await restrict_staff(db, denied_columns=["downtime_events.duration_min"])
    assert await view_and_result(http, token, result_id) == [(403, REFUSED), (403, REFUSED)]

    await db.execute(delete(ConnectionAccess).where(ConnectionAccess.role == "staff"))
    await db.commit()
    assert await view_and_result(http, token, result_id) == [(403, REFUSED), (403, REFUSED)]


@pytest.mark.parametrize("lost", ["the run has no tables, as in phase 1", "the run was purged"])
async def test_a_restricted_viewer_is_refused_when_the_runs_tables_are_lost(api, db, setup, lost):
    http, _, result_id, token = await shared(api, *turn_script(DOWNTIME_SQL, DOWNTIME_ANSWER))
    await restrict_staff(db, allowed_tables=["mills"])
    await db.execute(delete(QueryRun) if "purged" in lost else update(QueryRun).values(tables=[]))
    await db.commit()
    await login(http, STAFF)

    assert await view_and_result(http, token, result_id) == [(403, REFUSED), (403, REFUSED)]


async def test_only_the_owner_can_turn_a_link_on_or_off(api, setup):
    http, cid, _, token = await shared(api)
    await login(http, OTHER)

    on = await http.post(f"/conversations/{cid}/share")
    off = await http.delete(f"/conversations/{cid}/share")

    assert (on.status_code, off.status_code) == (404, 404)
    assert (await http.get(f"/shared/{token}")).status_code == 200


async def test_the_link_shows_what_the_owner_changed(api, db, setup, store):
    http, cid, _, token = await shared(api)
    await http.put(f"/conversations/{cid}/turns/1/chart", json=BAR)
    conversation = await store.get(uuid.UUID(cid))
    edited = uuid.uuid4()
    db.add(
        QueryRun(
            conversation_id=conversation.id,
            user_id=conversation.user_id,
            connection_id="plant_db",
            sql="SELECT prod_date, actual_tonnes FROM daily_production WHERE mill_id = 3",
            sql_hash="h",
            status="ok",
            tables=["daily_production"],
            result_id=edited,
            result_columns=[{"name": "prod_date", "type": "date"}, {"name": "actual_tonnes", "type": "number"}],
            result_rows=[["2026-12-19", 1904]],
        )
    )
    await db.commit()
    await store.set_override(conversation.id, 1, "result_id", str(edited))
    await store.set_override(conversation.id, 1, "sql_edited", True)

    turn = (await http.get(f"/shared/{token}")).json()["turns"][0]

    assert (turn["chart"], turn["result_id"], turn["sql_edited"]) == (BAR, str(edited), True)
    assert turn["query"]["sql"].endswith("WHERE mill_id = 3")


async def test_a_question_still_waiting_isnt_shown(api, setup):
    http, cid, _, token = await shared(api, *turn_script(), CLARIFY)
    await http.post(f"/conversations/{cid}/messages", json={"question": "And our scrap?"})
    await wait_for(http, cid, "awaiting_clarification", "failed")

    body = (await http.get(f"/shared/{token}")).json()

    assert [t["turn"] for t in body["turns"]] == [1]

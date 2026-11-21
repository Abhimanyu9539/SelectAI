"""The owner's chart for an answered turn: save it, reset it, and the overrides behind it.

Turns run on the real QueryService and PLANT_DB; only the model is scripted.
"""

import asyncio
import uuid

import pytest

from selectai.agent.store import ConversationStore
from selectai.appdb.models import QueryRun
from selectai.appdb.session import session_factory
from tests.fakes import FakeAnthropic
from tests.fixtures.agent import NO_RESULT_ANSWER, QUESTION, answer_msg, happy_script
from tests.fixtures.answers import GOOD_ANSWER
from tests.fixtures.api import (
    ADMIN,
    CLARIFY,
    OTHER,
    answer_with_last_result,
    login,
    start,
    wait_for,
)

pytestmark = pytest.mark.integration

BAR = {**GOOD_ANSWER["chart"], "type": "bar", "title": "Tonnes per day, as bars"}


@pytest.fixture
def store(db) -> ConversationStore:
    return ConversationStore(session_factory(db.bind))


async def answered(api, *more_script) -> tuple:
    """The admin's client and a conversation whose turn 1 has GOOD_ANSWER on a real result."""
    http = await api(FakeAnthropic([*happy_script()[:2], answer_with_last_result(GOOD_ANSWER), *more_script]))
    await login(http, ADMIN)
    cid = await start(http)
    r = await wait_for(http, cid, "answered", "failed")
    assert r.json()["status"] == "answered", r.json()["error"]
    return http, cid


async def overrides_of(http, cid) -> dict:
    return (await http.get(f"/conversations/{cid}")).json()["overrides"]


async def test_a_saved_chart_shows_in_the_conversation(api, setup):
    http, cid = await answered(api)
    assert await overrides_of(http, cid) == {}

    r = await http.put(f"/conversations/{cid}/turns/1/chart", json=BAR)

    assert (r.status_code, r.json()) == (200, {"chart": BAR})
    assert (await overrides_of(http, cid))["1"]["chart"] == BAR


async def test_a_chart_naming_a_missing_column_gives_422(api, setup):
    http, cid = await answered(api)

    r = await http.put(f"/conversations/{cid}/turns/1/chart", json={**BAR, "x": "nope", "split_by": "gone"})

    assert r.status_code == 422
    assert r.json() == {"detail": "Column 'nope' isn't in this result. Column 'gone' isn't in this result."}
    assert await overrides_of(http, cid) == {}


async def test_only_the_owner_can_change_a_chart(api, setup):
    http, cid = await answered(api)
    await http.put(f"/conversations/{cid}/turns/1/chart", json=BAR)

    await login(http, OTHER)
    put = await http.put(f"/conversations/{cid}/turns/1/chart", json={**BAR, "type": "area"})
    reset = await http.delete(f"/conversations/{cid}/turns/1/chart")

    assert (put.status_code, reset.status_code) == (404, 404)
    await login(http, ADMIN)
    assert (await overrides_of(http, cid))["1"]["chart"] == BAR


async def test_a_turn_without_an_answer_gives_404(api, setup):
    http, cid = await answered(api, CLARIFY)
    r = await http.post(f"/conversations/{cid}/messages", json={"question": "And our scrap?"})
    assert r.status_code == 202
    await wait_for(http, cid, "awaiting_clarification")

    for turn in (2, 9):  # still waiting for a reply, and never asked
        put = await http.put(f"/conversations/{cid}/turns/{turn}/chart", json=BAR)
        reset = await http.delete(f"/conversations/{cid}/turns/{turn}/chart")
        assert (put.status_code, reset.status_code) == (404, 404)
    assert await overrides_of(http, cid) == {}


async def test_reset_removes_only_the_chart(api, setup, store):
    http, cid = await answered(api)
    await http.put(f"/conversations/{cid}/turns/1/chart", json=BAR)
    await store.set_override(uuid.UUID(cid), 1, "sql_edited", True)

    r = await http.delete(f"/conversations/{cid}/turns/1/chart")

    assert r.status_code == 204
    assert (await overrides_of(http, cid))["1"] == {"sql_edited": True}
    again = await http.delete(f"/conversations/{cid}/turns/1/chart")
    assert again.status_code == 204


async def test_a_chart_is_checked_against_the_turns_current_result(api, db, setup, store):
    http, cid = await answered(api)
    conversation = await store.get(uuid.UUID(cid))
    edited = uuid.uuid4()
    db.add(
        QueryRun(
            conversation_id=conversation.id,
            user_id=conversation.user_id,
            connection_id="plant_db",
            sql="SELECT mill_code FROM mills",
            sql_hash="h",
            status="ok",
            result_id=edited,
            result_columns=[{"name": "mill_code", "type": "text"}],
        )
    )
    await db.commit()
    await store.set_override(conversation.id, 1, "result_id", str(edited))
    table = {**BAR, "type": "table", "x": "mill_code", "y": [], "highlight": None}

    old_columns = await http.put(f"/conversations/{cid}/turns/1/chart", json=BAR)
    new_columns = await http.put(f"/conversations/{cid}/turns/1/chart", json=table)

    assert old_columns.status_code == 422
    assert new_columns.status_code == 200


async def test_overrides_saved_at_once_are_all_kept(api, setup, store):
    _, cid = await answered(api)
    cid = uuid.UUID(cid)
    # Fill the pool first, so the writes run side by side instead of waiting to connect.
    await asyncio.gather(*[store.get(cid) for _ in range(3)])

    await asyncio.gather(
        store.set_override(cid, 1, "chart", BAR),
        store.set_override(cid, 1, "sql_edited", True),
        store.set_override(cid, 2, "chart", BAR),
    )

    assert (await store.get(cid)).overrides == {"1": {"chart": BAR, "sql_edited": True}, "2": {"chart": BAR}}


async def test_answered_turns_pair_each_question_with_its_answer(api, setup, store):
    http, cid = await answered(api, answer_msg(NO_RESULT_ANSWER), CLARIFY)
    await http.post(f"/conversations/{cid}/messages", json={"question": "And Mill 2?"})
    await wait_for(http, cid, "answered", "failed")
    await http.post(f"/conversations/{cid}/messages", json={"question": "And our scrap?"})
    r = await wait_for(http, cid, "awaiting_clarification", "failed")
    payloads = [e["payload"] for e in r.json()["events"] if e["type"] == "answer.completed"]
    cid = uuid.UUID(cid)

    # Turn 3 is still waiting for a reply, so it isn't listed.
    assert await store.answered_turns(cid) == [
        {"turn": 1, "question": QUESTION, "answer": payloads[0]},
        {"turn": 2, "question": "And Mill 2?", "answer": payloads[1]},
    ]
    assert await store.turn_answer(cid, 1) == payloads[0]
    assert await store.turn_answer(cid, 2) == payloads[1]
    assert await store.turn_answer(cid, 3) is None

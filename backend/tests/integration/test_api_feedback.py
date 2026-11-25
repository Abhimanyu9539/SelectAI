"""Thumbs up and down on an answer, and the admins' review queue with each conversation's full trace.

Turns run on the real QueryService and PLANT_DB; only the model is scripted.
"""

import uuid

import pytest
from sqlalchemy import func, select

from selectai.appdb.models import Feedback, User
from tests.fakes import FakeAnthropic, msg
from tests.fixtures.agent import QUESTION, SQL, tool_use
from tests.fixtures.answers import GOOD_ANSWER
from tests.fixtures.api import ADMIN, CLARIFY, OTHER, STAFF, answer_with_last_result, login, start, wait_for

pytestmark = pytest.mark.integration

NOT_FOUND = {"detail": "Feedback not found."}


def turn_script(sql=SQL) -> list:
    return [msg(tool_use("t1", "run_sql", sql=sql), stop_reason="tool_use"), answer_with_last_result(GOOD_ANSWER)]


async def answered(api, email=STAFF, script=None) -> tuple:
    """The user's client and their conversation, once turn 1 has its answer."""
    http = await api(FakeAnthropic([*(script or turn_script())]))
    await login(http, email)
    return http, await ask(http)


async def ask(http, question=QUESTION) -> str:
    cid = await start(http, question)
    body = (await wait_for(http, cid, "answered", "failed")).json()
    assert body["status"] == "answered", body["error"]
    return cid


async def rate(http, cid, rating="down", turn=1, **comment) -> str:
    r = await http.post("/feedback", json={"conversation_id": cid, "turn": turn, "rating": rating, **comment})
    assert r.status_code == 200, r.text
    return r.json()["id"]


async def queue(http, **filters) -> list[dict]:
    r = await http.get("/feedback", params=filters)
    assert r.status_code == 200, r.text
    return r.json()


async def test_a_thumbs_down_reaches_the_review_queue(api, setup):
    http, cid = await answered(api)

    r = await http.post(
        "/feedback", json={"conversation_id": cid, "turn": 1, "rating": "down", "comment": "  wrong mill "}
    )

    assert r.status_code == 200
    assert r.json() == {"id": r.json()["id"], "rating": "down"}
    await login(http, ADMIN)
    [row] = await queue(http, rating="down", status="open")
    assert row == {
        "id": r.json()["id"],
        "conversation_id": cid,
        "turn": 1,
        "rating": "down",
        "comment": "wrong mill",
        "status": "open",
        "user_name": "Staff",
        "connection_id": "plant_db",
        "question": QUESTION,
        "created_at": row["created_at"],
    }


async def test_changing_the_rating_updates_the_same_row(api, setup):
    http, cid = await answered(api)
    before = (await http.get(f"/conversations/{cid}")).json()["feedback"]

    first = await rate(http, cid, "down", comment="wrong mill")
    second = await rate(http, cid, "up", comment="  ")

    assert second == first
    assert before == {}
    assert (await http.get(f"/conversations/{cid}")).json()["feedback"] == {"1": "up"}
    await login(http, ADMIN)
    assert [(f["rating"], f["comment"]) for f in await queue(http)] == [("up", None)]


async def test_resolving_and_changing_it_later(api, db, setup):
    http, cid = await answered(api)
    id = await rate(http, cid, "down", comment="wrong mill")

    async def stored() -> tuple:
        db.expire_all()
        f = await db.get(Feedback, uuid.UUID(id))
        return f.status, f.resolution, f.resolved_by

    await login(http, ADMIN)
    r = await http.post(f"/feedback/{id}/resolve", json={"resolution": "Added a glossary term"})
    admin_id = await db.scalar(select(User.id).where(User.email == ADMIN))

    assert r.status_code == 200
    assert await stored() == ("resolved", "Added a glossary term", admin_id)
    assert await queue(http, status="open") == []
    assert [f["id"] for f in await queue(http, status="resolved")] == [id]

    # Sending the same feedback again leaves it resolved. A new comment opens it again.
    await login(http, STAFF)
    await rate(http, cid, "down", comment="wrong mill")
    assert (await stored())[0] == "resolved"
    await rate(http, cid, "down", comment="still the wrong mill")
    assert await stored() == ("open", None, None)


async def test_the_queue_is_newest_first_and_filtered(api, setup):
    http, cid = await answered(api, script=[*turn_script(), *turn_script(), *turn_script()])
    await http.post(f"/conversations/{cid}/messages", json={"question": "And Mill 2?"})
    await wait_for(http, cid, "answered", "failed")
    other = await ask(http, "What about Mill 1?")

    await rate(http, cid, "down", turn=1)
    await rate(http, other, "up", turn=1)
    await rate(http, cid, "down", turn=2)

    assert (await http.get(f"/conversations/{cid}")).json()["feedback"] == {"1": "down", "2": "down"}
    await login(http, ADMIN)
    assert [f["question"] for f in await queue(http)] == ["And Mill 2?", "What about Mill 1?", QUESTION]
    assert [f["question"] for f in await queue(http, rating="up")] == ["What about Mill 1?"]
    assert len(await queue(http, connection_id="plant_db")) == 3
    assert await queue(http, connection_id="quality_db") == []


async def test_the_detail_has_the_answer_and_the_full_trace(api, setup):
    http, cid = await answered(api, script=[*turn_script(), *turn_script(SQL + " DESC")])
    id = await rate(http, cid, "down", comment="wrong mill")
    await ask(http, "The same, newest first?")  # another conversation: its trace must stay out
    await login(http, ADMIN)

    body = (await http.get(f"/feedback/{id}")).json()

    [listed] = await queue(http)
    answer, trace = body.pop("answer"), body.pop("trace")
    assert body == listed
    assert answer["answer"]["title"] == GOOD_ANSWER["title"]

    events = trace["events"]
    assert [e["seq"] for e in events] == list(range(1, len(events) + 1))
    assert (events[0]["type"], events[0]["turn"]) == ("turn.started", 1)
    assert (events[-1]["type"], events[-1]["payload"]) == ("answer.completed", answer)

    messages = trace["messages"]
    assert [(m["position"], m["role"]) for m in messages] == [
        (1, "user"),
        (2, "assistant"),
        (3, "user"),
        (4, "assistant"),
    ]
    assert messages[1]["content"][0]["input"] == {"sql": SQL}

    [run] = trace["runs"]
    assert set(run) == {
        "id",
        "created_at",
        "status",
        "sql",
        "final_sql",
        "tables",
        "rows_scanned_estimate",
        "rows_returned",
        "duration_s",
        "error",
    }
    assert (run["status"], run["sql"], run["tables"], run["error"]) == ("ok", SQL, ["daily_production"], None)
    assert run["rows_returned"] > 0


async def test_a_resolved_one_says_who_resolved_it_and_their_note(api, setup):
    http, cid = await answered(api)
    id = await rate(http, cid, "down", comment="wrong mill")
    await login(http, ADMIN)

    before = (await http.get(f"/feedback/{id}")).json()
    await http.post(f"/feedback/{id}/resolve", json={"resolution": " Added a glossary term "})
    after = (await http.get(f"/feedback/{id}")).json()

    assert "resolved" not in before
    assert after.pop("resolved") == {"by": "Admin", "note": "Added a glossary term"}
    assert after == {**before, "status": "resolved"}


async def test_only_the_owner_rates_an_answer(api, db, setup):
    http, cid = await answered(api)
    await login(http, OTHER)

    r = await http.post("/feedback", json={"conversation_id": cid, "turn": 1, "rating": "down"})

    assert (r.status_code, r.json()) == (404, {"detail": "Conversation not found."})
    assert await db.scalar(select(func.count()).select_from(Feedback)) == 0


async def test_a_turn_without_an_answer_cant_be_rated(api, db, setup):
    http = await api(FakeAnthropic([CLARIFY]))
    await login(http, STAFF)
    cid = await start(http)
    await wait_for(http, cid, "awaiting_clarification", "failed")

    for turn in (1, 2):
        r = await http.post("/feedback", json={"conversation_id": cid, "turn": turn, "rating": "up"})
        assert (r.status_code, r.json()) == (422, {"detail": "There's no answer to rate yet."})
    assert await db.scalar(select(func.count()).select_from(Feedback)) == 0


async def test_the_rating_and_the_comment_length_are_checked(api, setup):
    http, cid = await answered(api)
    body = {"conversation_id": cid, "turn": 1, "rating": "down"}

    assert (await http.post("/feedback", json={**body, "rating": "meh"})).status_code == 422
    assert (await http.post("/feedback", json={**body, "comment": "x" * 1001})).status_code == 422
    assert (await http.post("/feedback", json={**body, "comment": "x" * 1000})).status_code == 200


async def test_staff_cant_open_the_review_queue(api, db, setup):
    http, cid = await answered(api)
    id = await rate(http, cid)

    responses = [
        await http.get("/feedback"),
        await http.get(f"/feedback/{id}"),
        await http.post(f"/feedback/{id}/resolve", json={"resolution": "done"}),
    ]

    for r in responses:
        assert (r.status_code, r.json()) == (403, {"detail": "Only admins can do this."})
    assert await db.scalar(select(Feedback.status)) == "open"


async def test_feedback_needs_a_signed_in_user(api, setup):
    http = await api()
    id = uuid.uuid4()

    responses = [
        await http.post("/feedback", json={"conversation_id": str(id), "turn": 1, "rating": "up"}),
        await http.get("/feedback"),
        await http.get(f"/feedback/{id}"),
        await http.post(f"/feedback/{id}/resolve", json={"resolution": "done"}),
    ]

    assert [r.status_code for r in responses] == [401, 401, 401, 401]


async def test_unknown_feedback_gives_404(api, setup):
    http = await api()
    await login(http, ADMIN)
    id = uuid.uuid4()

    detail = await http.get(f"/feedback/{id}")
    resolved = await http.post(f"/feedback/{id}/resolve", json={"resolution": "done"})

    assert (detail.status_code, detail.json()) == (404, NOT_FOUND)
    assert (resolved.status_code, resolved.json()) == (404, NOT_FOUND)


async def test_deleting_the_conversation_deletes_its_feedback(api, db, setup):
    http, cid = await answered(api)
    await rate(http, cid)

    assert (await http.delete(f"/conversations/{cid}")).status_code == 204

    assert await db.scalar(select(func.count()).select_from(Feedback)) == 0

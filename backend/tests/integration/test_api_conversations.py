"""Conversation endpoints: start, follow up, resume, list, read and delete, with staff never seeing SQL.

Turns run on the real QueryService and PLANT_DB; only the model is scripted.
"""

import asyncio
import json

import anthropic
import pytest

from selectai.appdb.accounts import create_user
from selectai.appdb.session import session_factory
from selectai.catalog.sync import sync_schema
from selectai.config import get_settings
from selectai.connections.registry import seed_connections, set_scan_limit
from tests.fakes import FakeAnthropic, msg
from tests.fixtures.agent import (
    NO_RESULT_ANSWER,
    QUESTION,
    SQL,
    answer_msg,
    happy_script,
    tool_use,
)
from tests.fixtures.answers import GOOD_ANSWER
from tests.fixtures.api import make_app, serve

pytestmark = pytest.mark.integration

PASSWORD = "correct-horse-battery"
ADMIN, STAFF, OTHER = "admin@local.test", "staff@local.test", "other@local.test"
BUSY = "Select AI is still working on this conversation."
DOWNTIME_QUESTION = "Which mill had the most downtime in the last 7 days?"
BIG = "SELECT event_id FROM coil_events"  # about 138,240 rows scanned: over the staff limit below
NARROWER = "SELECT event_id FROM coil_events WHERE coil_id = 1"
SQL_KEYS = {"sql", "final_sql", "narrower_sql"}

CLARIFY = msg(
    tool_use(
        "c1",
        "ask_user",
        question="Which scrap do you mean?",
        options=[
            {
                "label": "Slab rejections",
                "detail": "Slabs rejected at the caster",
                "tables": ["slab_rejections"],
            },
            {
                "label": "Coil downgrades",
                "detail": "Coils downgraded at inspection",
                "tables": ["coils"],
            },
        ],
    ),
    stop_reason="tool_use",
)
GO_AHEAD = msg(
    tool_use(
        "g1",
        "request_go_ahead",
        sql=BIG,
        reason="It reads every coil event.",
        narrower_sql=NARROWER,
        narrower_label="Only coil 1",
    ),
    stop_reason="tool_use",
)


def answer_with_last_result(answer: dict):
    """A script item: the final answer, pointing at the result the last run_sql in the request made."""

    def respond(request: dict) -> anthropic.types.Message:
        for message in reversed(request["messages"]):
            for block in message["content"]:
                if block.get("type") == "tool_result":
                    content = json.loads(block["content"])
                    if "result_id" in content:
                        return answer_msg({**answer, "result_id": content["result_id"]})
        raise AssertionError("no run_sql result in the request")

    return respond


def sql_keys_in(data) -> list[str]:
    """Every key named like SQL anywhere in the JSON value."""
    if isinstance(data, dict):
        found = [k for k in data if k in SQL_KEYS]
        return found + [k for v in data.values() for k in sql_keys_in(v)]
    if isinstance(data, list):
        return [k for v in data for k in sql_keys_in(v)]
    return []


@pytest.fixture
async def setup(db):
    """Three users, both connections, PLANT_DB's synced schema, and a staff scan limit that BIG goes over."""
    settings = get_settings()
    for email, role in [(ADMIN, "admin"), (STAFF, "staff"), (OTHER, "admin")]:
        await create_user(db, email, email.split("@")[0].title(), role, PASSWORD)
    await seed_connections(db, settings)
    await sync_schema(db, "plant_db", settings.plant_db_ro_url)
    await set_scan_limit(db, "staff", "plant_db", 50_000)


async def login(http, email):
    r = await http.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200
    return r


async def start(http, question=QUESTION, connection_id="plant_db") -> str:
    r = await http.post(
        "/conversations", json={"question": question, "connection_id": connection_id}
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def wait_for(http, cid, *statuses):
    """GET the conversation every 50 ms until its status is one of these; fail after 5 s."""
    async with asyncio.timeout(5):
        while True:
            r = await http.get(f"/conversations/{cid}")
            if r.json()["status"] in statuses:
                return r
            await asyncio.sleep(0.05)


def events_of(r, type: str) -> list[dict]:
    return [e for e in r.json()["events"] if e["type"] == type]


async def test_admin_gets_an_answer_with_its_sql(api, setup):
    script = [*happy_script()[:2], answer_with_last_result(GOOD_ANSWER)]
    http = await api(FakeAnthropic(script))
    await login(http, ADMIN)

    cid = await start(http)
    r = await wait_for(http, cid, "answered", "failed")

    body = r.json()
    assert body["status"] == "answered", body["error"]
    assert body["id"] == cid
    assert body["title"] == GOOD_ANSWER["title"]
    assert (body["connection_id"], body["turn"], body["error"]) == ("plant_db", 1, None)
    assert body["events"][0]["type"] == "turn.started"
    [completed] = events_of(r, "answer.completed")
    assert completed["payload"]["query"]["sql"] == SQL
    seqs = [e["seq"] for e in body["events"]]
    assert seqs == sorted(seqs)


async def test_staff_never_sees_sql(api, setup):
    script = [
        GO_AHEAD,
        msg(tool_use("t2", "run_sql", sql=BIG), stop_reason="tool_use"),
        answer_with_last_result({**GOOD_ANSWER, "chart": None}),
    ]
    http = await api(FakeAnthropic(script))
    responses = [await login(http, STAFF)]
    r = await http.post(
        "/conversations", json={"question": QUESTION, "connection_id": "plant_db"}
    )
    responses.append(r)
    cid = r.json()["id"]

    paused = await wait_for(http, cid, "awaiting_approval", "failed")
    responses.append(paused)
    assert paused.json()["status"] == "awaiting_approval", paused.json()["error"]
    [approval] = events_of(paused, "approval.requested")
    assert approval["payload"]["narrower"]["label"] == "Only coil 1"
    assert "sql" not in approval["payload"]["narrower"]

    resumed = await http.post(f"/conversations/{cid}/resume", json={"decision": "run"})
    responses.append(resumed)
    assert resumed.status_code == 202
    answered = await wait_for(http, cid, "answered", "failed")
    responses.append(answered)
    assert answered.json()["status"] == "answered", answered.json()["error"]
    [completed] = events_of(answered, "answer.completed")
    assert completed["payload"]["query"]["rows_returned"] == 1000
    responses.append(await http.get("/conversations"))

    for r in responses:
        assert sql_keys_in(r.json()) == [], r.text
        assert "SELECT" not in r.text


async def test_a_follow_up_while_busy_gives_409_and_after_it_202(api, setup):
    gate = asyncio.Event()
    answer = answer_msg(NO_RESULT_ANSWER)
    http = await api(FakeAnthropic([answer, answer], gate=gate))
    await login(http, ADMIN)
    cid = await start(http)

    busy = await http.post(
        f"/conversations/{cid}/messages", json={"question": "And Mill 2?"}
    )
    assert busy.status_code == 409
    assert busy.json() == {"detail": BUSY}

    gate.set()
    await wait_for(http, cid, "answered")
    follow_up = await http.post(
        f"/conversations/{cid}/messages", json={"question": "And Mill 2?"}
    )
    assert follow_up.status_code == 202
    r = await wait_for(http, cid, "answered")
    assert r.json()["turn"] == 2


async def test_two_resumes_at_once_give_one_202_and_one_409(api, setup):
    http = await api(FakeAnthropic([CLARIFY, answer_msg(NO_RESULT_ANSWER)]))
    await login(http, ADMIN)
    cid = await start(http)
    await wait_for(http, cid, "awaiting_clarification")

    replies = await asyncio.gather(
        *[
            http.post(
                f"/conversations/{cid}/resume", json={"choice": "Slab rejections"}
            )
            for _ in range(2)
        ]
    )

    assert sorted(r.status_code for r in replies) == [202, 409]
    r = await wait_for(http, cid, "answered", "failed")
    assert r.json()["status"] == "answered"
    picked = [
        e for e in events_of(r, "step.finished") if e["payload"]["step_id"] == "c1"
    ]
    assert len(picked) == 1


async def test_resume_when_not_paused_gives_409(api, setup):
    http = await api(FakeAnthropic([answer_msg(NO_RESULT_ANSWER)]))
    await login(http, ADMIN)
    cid = await start(http)
    await wait_for(http, cid, "answered")

    r = await http.post(
        f"/conversations/{cid}/resume", json={"choice": "Slab rejections"}
    )

    assert r.status_code == 409


async def test_a_decision_on_a_clarification_gives_422(api, setup):
    http = await api(FakeAnthropic([CLARIFY]))
    await login(http, ADMIN)
    cid = await start(http)
    await wait_for(http, cid, "awaiting_clarification")

    r = await http.post(f"/conversations/{cid}/resume", json={"decision": "run"})

    assert r.status_code == 422
    assert r.json() == {"detail": "Pick one of the options or type a reply."}
    after = await http.get(f"/conversations/{cid}")
    assert after.json()["status"] == "awaiting_clarification"


async def test_another_users_conversation_is_404(api, setup):
    http = await api(FakeAnthropic([CLARIFY]))
    await login(http, ADMIN)
    cid = await start(http)
    await wait_for(http, cid, "awaiting_clarification")

    await login(http, OTHER)
    tries = [
        await http.get(f"/conversations/{cid}"),
        await http.post(f"/conversations/{cid}/messages", json={"question": "Hi?"}),
        await http.post(
            f"/conversations/{cid}/resume", json={"choice": "Slab rejections"}
        ),
        await http.delete(f"/conversations/{cid}"),
    ]
    assert [r.status_code for r in tries] == [404, 404, 404, 404]
    assert (await http.get("/conversations")).json() == []

    await login(http, ADMIN)
    r = await http.get(f"/conversations/{cid}")
    assert r.json()["status"] == "awaiting_clarification"


async def test_list_finds_a_conversation_by_its_words(api, setup):
    answer = answer_msg(NO_RESULT_ANSWER)
    http = await api(FakeAnthropic([answer, answer]))
    await login(http, ADMIN)
    first = await start(http, DOWNTIME_QUESTION)
    await wait_for(http, first, "answered")
    second = await start(http)
    await wait_for(http, second, "answered")

    found = (await http.get("/conversations", params={"q": "downtime"})).json()

    assert [c["id"] for c in found] == [first]
    assert set(found[0]) == {"id", "title", "connection_id", "status", "updated_at"}
    assert (found[0]["connection_id"], found[0]["status"]) == ("plant_db", "answered")
    everything = (await http.get("/conversations", params={"q": ""})).json()
    assert [c["id"] for c in everything] == [second, first]
    assert (await http.get("/conversations", params={"q": "ladle"})).json() == []
    other_db = await http.get("/conversations", params={"connection_id": "quality_db"})
    assert other_db.json() == []


async def test_delete_gives_204_then_404(api, setup):
    http = await api(FakeAnthropic([answer_msg(NO_RESULT_ANSWER)]))
    await login(http, ADMIN)
    cid = await start(http)
    await wait_for(http, cid, "answered")

    r = await http.delete(f"/conversations/{cid}")

    assert r.status_code == 204
    assert (await http.get(f"/conversations/{cid}")).status_code == 404


async def test_bad_questions_and_unknown_connections_are_refused(api, setup):
    http = await api()
    await login(http, ADMIN)

    def ask(question, connection_id="plant_db"):
        return http.post(
            "/conversations",
            json={"question": question, "connection_id": connection_id},
        )

    assert (await ask("")).status_code == 422
    assert (await ask("   ")).status_code == 422
    assert (await ask("x" * 2001)).status_code == 422
    unknown = await ask(QUESTION, "nope_db")
    assert unknown.status_code == 404
    assert (await http.get("/conversations")).json() == []


async def test_conversations_need_a_signed_in_user(api, setup):
    http = await api()

    assert (await http.get("/conversations")).status_code == 401
    r = await http.post(
        "/conversations", json={"question": QUESTION, "connection_id": "plant_db"}
    )
    assert r.status_code == 401


async def test_shutdown_cancels_a_running_turn_and_the_next_start_fails_it(
    db, app_db, setup
):
    gate = (
        asyncio.Event()
    )  # never set: the turn waits for the model until it is cancelled
    sf = session_factory(db.bind)
    app = make_app(app_db, sf, FakeAnthropic([answer_msg(NO_RESULT_ANSWER)], gate=gate))
    async with serve(app) as http:
        await login(http, ADMIN)
        cid = await start(http)
        turns = set(app.state.turns)

    assert len(turns) == 1
    assert all(t.cancelled() for t in turns)
    async with serve(make_app(app_db, sf)) as http:
        await login(http, ADMIN)
        r = await http.get(f"/conversations/{cid}")
    assert r.json()["status"] == "failed"
    assert r.json()["error"] == "Select AI restarted while answering. Ask again."

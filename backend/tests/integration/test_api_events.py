"""The live event stream: replay from a point, then live events, each sent once, ending with stream.end."""

import asyncio
import json

import pytest

from selectai.agent.events import Event
from selectai.appdb.session import session_factory
from tests.fakes import FakeAnthropic, msg
from tests.fixtures.agent import QUESTION, happy_script, tool_use
from tests.fixtures.answers import GOOD_ANSWER
from tests.fixtures.api import (
    ADMIN,
    BIG,
    CLARIFY,
    GO_AHEAD,
    OTHER,
    STAFF,
    answer_with_last_result,
    login,
    make_app,
    serve,
    sql_keys_in,
    start,
    wait_for,
)

pytestmark = pytest.mark.integration

# The happy path's events: turn start, read schema, write SQL, run it, answer.
HAPPY_TYPES = [
    "turn.started",
    *["step.started", "step.finished"] * 3,
    "answer.completed",
]


def happy() -> list:
    return [*happy_script()[:2], answer_with_last_result(GOOD_ANSWER)]


def parse_sse(text: str) -> list[dict]:
    """The messages of an SSE body: each one's data (parsed JSON), plus its id and event fields (None if absent).

    Comment lines (pings) are skipped.
    """
    messages = []
    for block in text.replace("\r\n", "\n").split("\n\n"):
        fields = dict(
            line.split(": ", 1)
            for line in block.split("\n")
            if line and not line.startswith(":")
        )
        if "data" in fields:
            messages.append(
                {
                    "id": fields.get("id"),
                    "event": fields.get("event"),
                    **json.loads(fields["data"]),
                }
            )
    return messages


async def stream_while_running(app, http, cid, gate: asyncio.Event) -> list[dict]:
    """Open the stream while the turn is held by `gate`, release it once the stream has subscribed, and
    return the messages.

    The spy also puts turn.started (seq 1) in the stream's queue, as if it had been published between
    subscribing and the replay, so the replay and the queue both hold it.
    """
    subscribed = asyncio.Event()
    subscribe = app.state.bus.subscribe

    def spy(conversation_id):
        queue = subscribe(conversation_id)
        queue.put_nowait(Event(1, "turn.started", {"turn": 1, "question": QUESTION}))
        subscribed.set()
        return queue

    app.state.bus.subscribe = spy
    stream = asyncio.create_task(http.get(f"/conversations/{cid}/events"))
    await asyncio.wait_for(subscribed.wait(), 5)
    gate.set()
    r = await asyncio.wait_for(stream, 5)
    assert r.status_code == 200
    return parse_sse(r.text)


async def test_after_a_finished_turn_the_stream_replays_it_and_ends(api, setup):
    http = await api(FakeAnthropic(happy()))
    await login(http, ADMIN)
    cid = await start(http)
    await wait_for(http, cid, "answered")

    r = await http.get(f"/conversations/{cid}/events")

    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/event-stream")
    assert r.headers["cache-control"] == "no-cache, no-transform"
    assert r.headers["x-accel-buffering"] == "no"
    messages = parse_sse(r.text)
    assert [m["type"] for m in messages] == [*HAPPY_TYPES, "stream.end"]
    seqs = [m["seq"] for m in messages[:-1]]
    assert seqs == sorted(set(seqs))
    assert [m["id"] for m in messages[:-1]] == [str(s) for s in seqs]
    assert messages[-1] == {
        "id": None,
        "event": None,
        "seq": 0,
        "type": "stream.end",
        "payload": {},
    }
    assert all(m["event"] is None for m in messages)
    assert messages[-2]["payload"]["query"]["sql"]  # admin sees the SQL


async def test_the_stream_resumes_after_a_seq(api, setup):
    http = await api(FakeAnthropic(happy()))
    await login(http, ADMIN)
    cid = await start(http)
    await wait_for(http, cid, "answered")
    url = f"/conversations/{cid}/events"

    by_query = parse_sse((await http.get(url, params={"after": 3})).text)
    by_header = parse_sse((await http.get(url, headers={"Last-Event-ID": "3"})).text)
    both = parse_sse(
        (await http.get(url, params={"after": 6}, headers={"Last-Event-ID": "3"})).text
    )

    expected = list(range(4, len(HAPPY_TYPES) + 1))
    for messages in (by_query, by_header, both):
        assert [m["seq"] for m in messages[:-1]] == expected
        assert messages[-1]["type"] == "stream.end"


async def test_live_events_arrive_in_order_exactly_once(db, app_db, setup):
    gate = asyncio.Event()
    app = make_app(app_db, session_factory(db.bind), FakeAnthropic(happy(), gate=gate))
    async with serve(app) as http:
        await login(http, ADMIN)
        cid = await start(http)

        messages = await stream_while_running(app, http, cid, gate)

    assert [m["type"] for m in messages] == [*HAPPY_TYPES, "stream.end"]
    assert [m["seq"] for m in messages[:-1]] == list(range(1, len(HAPPY_TYPES) + 1))


async def test_staff_never_get_sql_in_the_stream(db, app_db, setup):
    gate = asyncio.Event()
    script = [
        GO_AHEAD,
        msg(tool_use("t2", "run_sql", sql=BIG), stop_reason="tool_use"),
        answer_with_last_result({**GOOD_ANSWER, "chart": None}),
    ]
    app = make_app(app_db, session_factory(db.bind), FakeAnthropic(script, gate=gate))
    async with serve(app) as http:
        await login(http, STAFF)
        cid = await start(http)

        live = await stream_while_running(app, http, cid, gate)
        paused = await http.get(f"/conversations/{cid}/events")
        resumed = await http.post(
            f"/conversations/{cid}/resume", json={"decision": "run"}
        )
        assert resumed.status_code == 202
        await wait_for(http, cid, "answered")
        answered = await http.get(f"/conversations/{cid}/events")

    assert [m["type"] for m in live][-2:] == ["approval.requested", "stream.end"]
    approval = live[-2]["payload"]
    assert "sql" not in approval
    assert "sql" not in approval["narrower"]
    assert approval["narrower"]["label"] == "Only coil 1"
    assert parse_sse(paused.text)[-2]["type"] == "approval.requested"
    assert parse_sse(answered.text)[-2]["type"] == "answer.completed"
    assert sql_keys_in(live) == []
    assert "SELECT" not in json.dumps(live)
    for r in (paused, answered):
        assert sql_keys_in(parse_sse(r.text)) == []
        assert "SELECT" not in r.text


async def test_another_users_stream_is_404(api, setup):
    http = await api(FakeAnthropic([CLARIFY]))
    await login(http, ADMIN)
    cid = await start(http)
    await wait_for(http, cid, "awaiting_clarification")
    assert (await http.get(f"/conversations/{cid}/events")).status_code == 200

    await login(http, OTHER)
    r = await http.get(f"/conversations/{cid}/events")

    assert r.status_code == 404

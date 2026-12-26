"""SQL that the model writes in its sentences never reaches staff: not live, not stored, and not through a share link."""

import json

import pytest

from selectai.appdb.session import session_factory
from tests.fakes import FakeAnthropic, Streamed, msg
from tests.fixtures.agent import SQL, answer_msg, tool_use
from tests.fixtures.answers import GOOD_ANSWER
from tests.fixtures.api import ADMIN, STAFF, answer_with_last_result, login, make_app, serve, start, wait_for

pytestmark = pytest.mark.integration

LEAK = "The query was: select coil_id, status from coils order by prod_date."
HIDDEN = "This part contains SQL, which only admins can see."
NO_RESULT = {**GOOD_ANSWER, "title": LEAK, "answer": LEAK, "result_id": None, "chart": None, "tables_used": []}


async def test_staff_dont_get_it_live_or_stored(db, app_db, setup):
    text = json.dumps(NO_RESULT)
    pieces = [text[i : i + 7] for i in range(0, len(text), 7)]
    model = FakeAnthropic([Streamed(pieces, answer_msg(NO_RESULT))])
    app = make_app(app_db, session_factory(db.bind), model)
    async with serve(app) as http:
        published = []
        publish = app.state.bus.publish

        def spy(conversation_id, event):
            published.append(event)
            publish(conversation_id, event)

        app.state.bus.publish = spy
        await login(http, STAFF)
        cid = await start(http)
        stored = await wait_for(http, cid, "answered")
        stream = await http.get(f"/conversations/{cid}/events")
        history = await http.get("/conversations")

    live = "".join(e.payload["text"] for e in published if e.type == "answer.delta")
    assert live.startswith("The query was: ")
    assert "coil_id" not in live
    assert stored.json()["events"][-1]["payload"]["answer"]["answer"] == HIDDEN
    assert [c["title"] for c in history.json()] == [HIDDEN]
    for r in (stored, stream, history):
        assert "coil_id" not in r.text
    assert "may not see SQL" in json.dumps(model.requests[0]["messages"])


async def test_staff_dont_get_it_in_an_admins_shared_answer(api, setup):
    run = msg(tool_use("t1", "run_sql", sql=SQL), stop_reason="tool_use")
    http = await api(FakeAnthropic([run, answer_with_last_result({**GOOD_ANSWER, "answer": LEAK})]))
    await login(http, ADMIN)
    cid = await start(http)
    own = await wait_for(http, cid, "answered")
    token = (await http.post(f"/conversations/{cid}/share")).json()["token"]
    as_admin = (await http.get(f"/shared/{token}")).json()
    await login(http, STAFF)
    as_staff = (await http.get(f"/shared/{token}")).json()

    assert LEAK in own.text
    assert as_admin["turns"][0]["answer"] == LEAK
    assert as_staff["turns"][0]["answer"] == HIDDEN

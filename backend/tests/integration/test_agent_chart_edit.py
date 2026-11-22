"""A chart change asked in words: a follow-up that answers with the earlier result and runs nothing.

Turns run on the real QueryService and PLANT_DB, so query_runs rows are real; only the model is scripted.
"""

import pytest
from sqlalchemy import func, select

from selectai.appdb.models import QueryRun
from tests.fakes import FakeAnthropic
from tests.fixtures.agent import happy_script
from tests.fixtures.answers import GOOD_ANSWER
from tests.fixtures.api import ADMIN, answer_with_last_result, login, start, wait_for

pytestmark = pytest.mark.integration

BAR_ANSWER = {**GOOD_ANSWER, "chart": {**GOOD_ANSWER["chart"], "type": "bar"}}


async def test_make_it_a_bar_chart_keeps_the_result_and_runs_no_query(api, db, setup):
    model = FakeAnthropic(
        [*happy_script()[:2], answer_with_last_result(GOOD_ANSWER), answer_with_last_result(BAR_ANSWER)]
    )
    http = await api(model)
    await login(http, ADMIN)
    cid = await start(http)
    await wait_for(http, cid, "answered", "failed")
    runs_after_turn_1 = await db.scalar(select(func.count()).select_from(QueryRun))
    calls_after_turn_1 = len(model.requests)

    await http.post(f"/conversations/{cid}/messages", json={"question": "Make it a bar chart."})
    body = (await wait_for(http, cid, "answered", "failed")).json()

    assert (body["status"], body["turn"]) == ("answered", 2), body["error"]
    first, second = [e["payload"] for e in body["events"] if e["type"] == "answer.completed"]
    assert second["result_id"] == first["result_id"]
    assert (first["answer"]["chart"]["type"], second["answer"]["chart"]["type"]) == ("line", "bar")
    assert runs_after_turn_1 > 0
    assert await db.scalar(select(func.count()).select_from(QueryRun)) == runs_after_turn_1
    assert len(model.requests) == calls_after_turn_1 + 1


async def test_the_model_is_told_to_change_a_chart_without_tools(api, setup):
    model = FakeAnthropic([*happy_script()[:2], answer_with_last_result(GOOD_ANSWER)])
    http = await api(model)
    await login(http, ADMIN)
    await wait_for(http, await start(http), "answered", "failed")

    assert (
        "8. If the user asks to change the chart, return a new answer for the same result_id without calling any tool."
        in model.requests[0]["system"][0]["text"]
    )

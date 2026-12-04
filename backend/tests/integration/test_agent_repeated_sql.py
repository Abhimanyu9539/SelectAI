"""SQL that already gave its rows isn't run again in the same turn: the model is told to answer instead."""

import json

import pytest

from tests.fakes import msg
from tests.fixtures.agent import OTHER_SQL, QUESTION, SQL, TODAY, answer_msg, events_of, ran, tool_use
from tests.fixtures.answers import GOOD_ANSWER

pytestmark = pytest.mark.integration


def run_sql(id: str, sql: str = SQL):
    return msg(tool_use(id, "run_sql", sql=sql), stop_reason="tool_use")


async def test_the_same_sql_runs_once_and_the_repeat_says_to_answer(make_agent):
    s = await make_agent([run_sql("t1"), run_sql("t2"), answer_msg(GOOD_ANSWER)], run_outcomes={SQL: ran()})

    result = await s.agent.first_turn(s.cid, QUESTION, s.tctx, TODAY)

    assert result.status == "answered"
    assert s.tctx.service.calls == [("run", SQL)]
    repeat = s.client.requests[2]["messages"][-1]["content"][0]
    assert (repeat["tool_use_id"], repeat["is_error"]) == ("t2", False)
    content = json.loads(repeat["content"])
    assert content["result_id"] == "r1" and "final answer" in content["message"]
    assert "rows" not in content
    # The user sees the one run, not the repeat.
    finished = [e.payload["step_id"] for e in await events_of(s) if e.type == "step.finished"]
    assert finished == ["write-t1", "t1"]


async def test_other_sql_still_runs(make_agent):
    s = await make_agent(
        [run_sql("t1"), run_sql("t2", OTHER_SQL), answer_msg(GOOD_ANSWER)],
        run_outcomes={SQL: ran(), OTHER_SQL: ran("r2")},
    )

    await s.agent.first_turn(s.cid, QUESTION, s.tctx, TODAY)

    assert s.tctx.service.calls == [("run", SQL), ("run", OTHER_SQL)]


async def test_sql_that_failed_can_run_again(make_agent):
    s = await make_agent(
        [run_sql("t1"), run_sql("t2"), run_sql("t3", OTHER_SQL), answer_msg(GOOD_ANSWER)],
        run_outcomes={SQL: ran(status="timeout", reason="It took too long."), OTHER_SQL: ran()},
    )

    await s.agent.first_turn(s.cid, QUESTION, s.tctx, TODAY)

    assert s.tctx.service.calls == [("run", SQL), ("run", SQL), ("run", OTHER_SQL)]

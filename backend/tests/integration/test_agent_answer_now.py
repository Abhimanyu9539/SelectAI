"""Once the model asks again for rows it already has, its next reply has to be the answer: it gets no more tool calls."""

import json

import pytest

from tests.fakes import msg
from tests.fixtures.agent import OTHER_SQL, QUESTION, SQL, TODAY, answer_msg, events_of, ran, tool_use
from tests.fixtures.answers import GOOD_ANSWER

pytestmark = pytest.mark.integration


def run_sql(id: str, sql: str = SQL):
    return msg(tool_use(id, "run_sql", sql=sql), stop_reason="tool_use")


def tool_choices(s) -> list[dict | None]:
    return [request.get("tool_choice") for request in s.client.requests]


NONE = {"type": "none"}


async def test_after_a_repeat_the_model_can_only_answer(make_agent):
    s = await make_agent([run_sql("t1"), run_sql("t2"), answer_msg(GOOD_ANSWER)], run_outcomes={SQL: ran()})

    result = await s.agent.first_turn(s.cid, QUESTION, s.tctx, TODAY)

    assert result.status == "answered"
    assert tool_choices(s) == [None, None, NONE]


async def test_different_queries_leave_the_tools_on(make_agent):
    s = await make_agent(
        [run_sql("t1"), run_sql("t2", OTHER_SQL), answer_msg(GOOD_ANSWER)],
        run_outcomes={SQL: ran(), OTHER_SQL: ran("r2")},
    )

    await s.agent.first_turn(s.cid, QUESTION, s.tctx, TODAY)

    assert tool_choices(s) == [None, None, None]


@pytest.mark.parametrize("filler", ["SELECT 1", "SELECT 1 AS x", "select 1 as placeholder where false;"])
async def test_a_query_for_nothing_isnt_run_once_there_are_rows(make_agent, filler):
    s = await make_agent([run_sql("t1"), run_sql("t2", filler), answer_msg(GOOD_ANSWER)], run_outcomes={SQL: ran()})

    result = await s.agent.first_turn(s.cid, QUESTION, s.tctx, TODAY)

    assert result.status == "answered"
    assert s.tctx.service.calls == [("run", SQL)]
    assert tool_choices(s) == [None, None, NONE]
    content = json.loads(s.client.requests[2]["messages"][-1]["content"][0]["content"])
    assert content.keys() == {"message"} and "final answer" in content["message"]
    finished = [e.payload["step_id"] for e in await events_of(s) if e.type == "step.finished"]
    assert finished == ["write-t1", "t1"]


@pytest.mark.parametrize("sql", ["SELECT 1", "SELECT 1400 / 2565.0 AS share"])
async def test_other_sql_without_a_table_still_runs(make_agent, sql):
    # Nothing to answer with yet, or a sum the model wants worked out.
    first = [] if sql == "SELECT 1" else [run_sql("t0")]
    s = await make_agent([*first, run_sql("t1", sql), run_sql("t2", OTHER_SQL), answer_msg(GOOD_ANSWER)],
                         run_outcomes={SQL: ran("r0"), sql: ran("r2"), OTHER_SQL: ran()})

    await s.agent.first_turn(s.cid, QUESTION, s.tctx, TODAY)

    assert ("run", sql) in s.tctx.service.calls
    assert NONE not in tool_choices(s)


async def test_a_new_query_beside_a_repeat_still_runs(make_agent):
    both = msg(tool_use("t2", "run_sql", sql=SQL), tool_use("t3", "run_sql", sql=OTHER_SQL), stop_reason="tool_use")
    s = await make_agent(
        [run_sql("t1"), both, answer_msg({**GOOD_ANSWER, "result_id": "r2"})],
        run_outcomes={SQL: ran(), OTHER_SQL: ran("r2")},
    )

    result = await s.agent.first_turn(s.cid, QUESTION, s.tctx, TODAY)

    assert result.answer.result_id == "r2"
    assert s.tctx.service.calls == [("run", SQL), ("run", OTHER_SQL)]
    assert tool_choices(s)[-1] == NONE


async def test_the_next_question_starts_with_the_tools_on(make_agent):
    s = await make_agent(
        [run_sql("t1"), run_sql("t2"), answer_msg(GOOD_ANSWER), run_sql("t3"), answer_msg(GOOD_ANSWER)],
        run_outcomes={SQL: ran()},
    )
    await s.agent.first_turn(s.cid, QUESTION, s.tctx, TODAY)

    await s.agent.follow_up(s.cid, "And again?", s.tctx, TODAY)

    assert tool_choices(s) == [None, None, NONE, None, None]


async def test_checking_a_query_that_already_ran_counts_as_a_repeat(make_agent):
    check = msg(tool_use("t2", "check_sql", sql=SQL), stop_reason="tool_use")
    s = await make_agent([run_sql("t1"), check, answer_msg(GOOD_ANSWER)], run_outcomes={SQL: ran()})

    result = await s.agent.first_turn(s.cid, QUESTION, s.tctx, TODAY)

    assert result.status == "answered"
    assert s.tctx.service.calls == [("run", SQL)]
    assert tool_choices(s) == [None, None, NONE]


async def test_checking_a_query_before_it_runs_is_fine(make_agent):
    check = msg(tool_use("t1", "check_sql", sql=SQL), stop_reason="tool_use")
    s = await make_agent([check, run_sql("t2"), answer_msg(GOOD_ANSWER)], run_outcomes={SQL: ran()})

    await s.agent.first_turn(s.cid, QUESTION, s.tctx, TODAY)

    assert s.tctx.service.calls == [("check", SQL), ("run", SQL)]
    assert NONE not in tool_choices(s)


@pytest.mark.parametrize("second", [SQL, "SELECT 1"])
async def test_a_repeat_in_the_same_reply_leaves_the_tools_on(make_agent, second):
    # The model hasn't seen the rows yet, so it isn't asking again for them.
    both = msg(tool_use("t1", "run_sql", sql=SQL), tool_use("t2", "run_sql", sql=second), stop_reason="tool_use")
    s = await make_agent([both, run_sql("t3", OTHER_SQL), answer_msg(GOOD_ANSWER)],
                         run_outcomes={SQL: ran(), "SELECT 1": ran("r9"), OTHER_SQL: ran("r2")})

    await s.agent.first_turn(s.cid, QUESTION, s.tctx, TODAY)

    assert s.tctx.service.calls.count(("run", SQL)) == 1
    assert NONE not in tool_choices(s)


async def test_the_row_of_a_filler_query_isnt_an_answer(make_agent):
    s = await make_agent(
        [run_sql("t1", "SELECT 1"), run_sql("t2", "SELECT 1 AS x"), run_sql("t3"), answer_msg(GOOD_ANSWER)],
        run_outcomes={"SELECT 1": ran("r8"), "SELECT 1 AS x": ran("r9"), SQL: ran()},
    )

    result = await s.agent.first_turn(s.cid, QUESTION, s.tctx, TODAY)

    assert result.status == "answered"
    assert NONE not in tool_choices(s)

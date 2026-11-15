"""The agent loop: scripted model replies (FakeAnthropic), scripted queries (FakeQueryService), the real app DB."""

import itertools
import json
import logging
import uuid

import anthropic
import httpx
import pytest

from selectai.agent.store import ConversationBusy
from selectai.appdb.models import QueryRun
from tests.fakes import Streamed, msg
from tests.fixtures.agent import (
    NO_RESULT_ANSWER,
    OTHER_SQL,
    QUESTION,
    SQL,
    TODAY,
    answer_msg,
    events_of,
    happy_script,
    ran,
    text,
    tool_use,
    without_cache_control,
)
from tests.fixtures.answers import GOOD_ANSWER

pytestmark = pytest.mark.integration


async def assert_failed(s, result, message: str) -> None:
    assert (result.status, result.error) == ("failed", message)
    row = await s.store.get(s.cid)
    assert (row.status, row.error) == ("failed", message)
    last = (await events_of(s))[-1]
    assert (last.type, last.payload) == ("error", {"message": message})


async def test_happy_path_answers_and_shows_each_step(make_agent):
    s = await make_agent(happy_script(), run_outcomes={SQL: ran()})

    result = await s.agent.first_turn(s.cid, QUESTION, s.tctx, TODAY)

    assert result.status == "answered" and result.answer.title == GOOD_ANSWER["title"]
    assert result.usage.input_tokens == 30
    row = await s.store.get(s.cid)
    assert (row.status, row.title) == ("answered", GOOD_ANSWER["title"])

    events = await events_of(s)
    assert [e.type for e in events] == [
        "turn.started",
        "step.started",
        "step.finished",
        "step.started",
        "step.finished",
        "step.started",
        "step.finished",
        "answer.completed",
    ]
    assert events[0].payload == {"turn": 1, "question": QUESTION}
    finished = [e.payload for e in events if e.type == "step.finished"]
    assert [(p["step_id"], p["kind"]) for p in finished] == [
        ("t1", "read_schema"),
        ("write-t2", "write_sql"),
        ("t2", "run"),
    ]
    assert finished[0]["label"].startswith("Read schema · ")
    assert [p["label"] for p in finished[1:]] == [
        "Wrote SQL",
        "Ran it · 0.42 s, 4 rows",
    ]
    assert events[-1].payload == {
        "answer": GOOD_ANSWER,
        "result_id": "r1",
        "query": None,
    }  # the fake service keeps no query_runs

    messages = await s.store.load_messages(s.cid)
    assert len(messages) == 6
    assert messages[1]["content"][0] == {
        "type": "thinking",
        "thinking": "",
        "signature": "sig-1",
    }


async def test_answer_text_streams_live_and_is_never_stored(make_agent):
    # The happy path, with the final answer's JSON arriving in 7-character pieces.
    answer_json = json.dumps(GOOD_ANSWER)
    pieces = [answer_json[i : i + 7] for i in range(0, len(answer_json), 7)]
    script = happy_script()
    script[-1] = Streamed(pieces, script[-1])
    s = await make_agent(script, run_outcomes={SQL: ran()})
    queue = s.agent.bus.subscribe(s.cid)

    result = await s.agent.first_turn(s.cid, QUESTION, s.tctx, TODAY)

    assert result.status == "answered"
    published = [queue.get_nowait() for _ in range(queue.qsize())]
    types = [e.type for e in published]
    deltas = [e for e in published if e.type == "answer.delta"]
    assert len(deltas) > 1 and all(e.seq == 0 for e in deltas)
    assert "".join(e.payload["text"] for e in deltas) == GOOD_ANSWER["answer"]
    assert types[-1] == "answer.completed"  # after every delta
    assert "answer.delta" not in [e.type for e in await events_of(s)]


async def test_every_request_starts_with_the_one_before(make_agent):
    s = await make_agent(happy_script(), run_outcomes={SQL: ran()})

    await s.agent.first_turn(s.cid, QUESTION, s.tctx, TODAY)

    sent = [without_cache_control(r["messages"]) for r in s.client.requests]
    assert len(sent) == 3
    for before, after in itertools.pairwise(sent):
        assert after[: len(before)] == before


async def test_an_invalid_answer_gets_one_more_try(make_agent):
    s = await make_agent(
        [msg(text("not json"), stop_reason="end_turn"), answer_msg(NO_RESULT_ANSWER)]
    )

    result = await s.agent.first_turn(s.cid, QUESTION, s.tctx, TODAY)

    assert result.status == "answered"
    messages = await s.store.load_messages(s.cid)
    assert len(messages) == 4
    assert messages[2]["content"][0]["text"].startswith(
        "Your final answer was not valid: "
    )


async def test_a_second_invalid_answer_fails(make_agent):
    s = await make_agent(
        [
            msg(text("not json"), stop_reason="end_turn"),
            msg(text("still not json"), stop_reason="end_turn"),
        ]
    )

    result = await s.agent.first_turn(s.cid, QUESTION, s.tctx, TODAY)

    await assert_failed(
        s, result, "Select AI couldn't put its answer together. Try asking again."
    )


@pytest.mark.parametrize(
    ("stop_reason", "message"),
    [
        ("refusal", "Select AI couldn't answer this question. Try rephrasing it."),
        ("max_tokens", "The answer was too long to finish. Try a narrower question."),
        ("stop_sequence", "Something went wrong while answering. Try again."),
    ],
)
async def test_other_stop_reasons_fail(make_agent, stop_reason, message):
    s = await make_agent([msg(stop_reason=stop_reason)])

    result = await s.agent.first_turn(s.cid, QUESTION, s.tctx, TODAY)

    await assert_failed(s, result, message)


async def test_an_api_error_fails_the_turn(make_agent):
    s = await make_agent(
        [anthropic.APIConnectionError(request=httpx.Request("POST", "http://x"))]
    )

    result = await s.agent.first_turn(s.cid, QUESTION, s.tctx, TODAY)

    await assert_failed(
        s, result, "The AI service isn't responding right now. Try again in a minute."
    )


async def test_an_unexpected_error_is_logged_and_fails_with_a_fixed_message(
    make_agent, caplog
):
    s = await make_agent(
        [RuntimeError("connection to 10.0.0.5 failed: password=hunter2")]
    )

    with caplog.at_level(logging.ERROR):
        result = await s.agent.first_turn(s.cid, QUESTION, s.tctx, TODAY)

    await assert_failed(s, result, "Something went wrong while answering. Try again.")
    assert all("hunter2" not in json.dumps(e.payload) for e in await events_of(s))
    assert any(r.exc_info for r in caplog.records)


async def test_too_many_model_calls_fail(make_agent):
    script = [
        msg(tool_use(f"t{i}", "search_schema", terms=["mill"]), stop_reason="tool_use")
        for i in range(3)
    ]
    s = await make_agent(script, agent_max_model_calls=2)

    result = await s.agent.first_turn(s.cid, QUESTION, s.tctx, TODAY)

    await assert_failed(
        s, result, "This question needed too many steps. Try a more specific question."
    )
    assert len(s.client.requests) == 2


async def test_a_tool_error_goes_back_to_claude(make_agent):
    rejected = ran(status="rejected", reason="Only SELECT statements can run.")
    s = await make_agent(
        [
            msg(tool_use("t1", "run_sql", sql=SQL), stop_reason="tool_use"),
            answer_msg(NO_RESULT_ANSWER),
        ],
        run_outcomes={SQL: rejected},
    )

    await s.agent.first_turn(s.cid, QUESTION, s.tctx, TODAY)

    [tool_result] = s.client.requests[1]["messages"][-1]["content"]
    assert (
        tool_result["type"],
        tool_result["tool_use_id"],
        tool_result["is_error"],
    ) == ("tool_result", "t1", True)
    assert "Only SELECT statements can run." in tool_result["content"]


async def test_tool_results_go_back_in_one_message_in_order(make_agent):
    s = await make_agent(
        [
            msg(
                tool_use("t1", "describe_tables", tables=["daily_production"]),
                tool_use("t2", "search_schema", terms=["mill"]),
                stop_reason="tool_use",
            ),
            answer_msg(NO_RESULT_ANSWER),
        ]
    )

    await s.agent.first_turn(s.cid, QUESTION, s.tctx, TODAY)

    last = s.client.requests[1]["messages"][-1]
    assert last["role"] == "user"
    assert [b["tool_use_id"] for b in last["content"]] == ["t1", "t2"]
    # describe_tables has no step chip; search_schema has one.
    assert [
        e.payload["step_id"] for e in await events_of(s) if e.type == "step.finished"
    ] == ["t2"]


async def test_wrote_sql_shows_once_for_each_new_sql(make_agent):
    s = await make_agent(
        [
            msg(
                tool_use("t1", "check_sql", sql=SQL),
                tool_use("t2", "run_sql", sql=SQL),
                stop_reason="tool_use",
            ),
            msg(tool_use("t3", "check_sql", sql=OTHER_SQL), stop_reason="tool_use"),
            answer_msg(GOOD_ANSWER),
        ],
        run_outcomes={SQL: ran()},
    )

    result = await s.agent.first_turn(s.cid, QUESTION, s.tctx, TODAY)

    assert result.status == "answered"
    finished = [e.payload for e in await events_of(s) if e.type == "step.finished"]
    assert [p["step_id"] for p in finished] == [
        "write-t1",
        "t1",
        "t2",
        "write-t3",
        "t3",
    ]


async def test_the_answer_carries_the_query_from_query_runs(db, make_agent):
    s = await make_agent([])
    result_id = uuid.uuid4()
    db.add(
        QueryRun(
            conversation_id=s.cid,
            user_id=s.user_id,
            connection_id="plant_db",
            sql=SQL,
            final_sql=SQL + " LIMIT 1001",
            sql_hash="h",
            status="ok",
            rows_scanned_estimate=56,
            rows_returned=4,
            truncated=False,
            duration_s=0.42,
            result_id=result_id,
            result_columns=[{"name": "prod_date"}, {"name": "actual_tonnes"}],
        )
    )
    await db.commit()
    # An answer about a result an earlier turn made, such as a chart change.
    s.client.script.append(answer_msg({**GOOD_ANSWER, "result_id": str(result_id)}))

    result = await s.agent.first_turn(s.cid, QUESTION, s.tctx, TODAY)

    assert result.status == "answered"
    completed = (await events_of(s))[-1]
    assert completed.payload["result_id"] == str(result_id)
    assert completed.payload["query"] == {
        "sql": SQL,
        "rows_scanned_estimate": 56,
        "rows_returned": 4,
        "truncated": False,
        "duration_s": 0.42,
    }


async def test_a_follow_up_continues_the_history_as_turn_2(make_agent):
    s = await make_agent([answer_msg(NO_RESULT_ANSWER), answer_msg(NO_RESULT_ANSWER)])
    await s.agent.first_turn(s.cid, QUESTION, s.tctx, TODAY)

    result = await s.agent.follow_up(s.cid, "And the day before?", s.tctx, TODAY)

    assert result.status == "answered"
    assert (await s.store.get(s.cid)).turn == 2
    started = [e.payload for e in await events_of(s) if e.type == "turn.started"]
    assert started == [
        {"turn": 1, "question": QUESTION},
        {"turn": 2, "question": "And the day before?"},
    ]
    first, second = (without_cache_control(r["messages"]) for r in s.client.requests)
    assert len(second) == 3 and second[: len(first)] == first
    assert "And the day before?" in second[2]["content"][0]["text"]


async def test_a_follow_up_on_a_running_conversation_is_refused(make_agent):
    s = await make_agent([])

    with pytest.raises(ConversationBusy):
        await s.agent.follow_up(s.cid, "And the day before?", s.tctx, TODAY)

    assert await s.store.load_messages(s.cid) == []
    assert await events_of(s) == []

"""Pause and resume: ask_user and request_go_ahead stop the turn until the user replies."""

import asyncio
import json
import uuid

import pytest

from selectai.agent.loop import ResumeInvalid, ResumeReply
from selectai.agent.store import ConversationBusy
from selectai.query.service import CheckOutcome
from tests.fakes import msg
from tests.fixtures.agent import (
    NO_RESULT_ANSWER,
    QUESTION,
    SCAN_LIMIT,
    SQL,
    TODAY,
    answer_msg,
    events_of,
    ran,
    tool_use,
)
from tests.fixtures.answers import GOOD_ANSWER

pytestmark = pytest.mark.integration

OPTIONS = [
    {
        "label": "Coil scrap by weight",
        "detail": "Tonnes of scrapped coil",
        "tables": ["coil_scrap"],
    },
    {
        "label": "Scrap rate",
        "detail": "Scrapped share of output",
        "tables": ["coil_scrap", "daily_production"],
    },
]
ASK = tool_use("t1", "ask_user", question="Which scrap do you mean?", options=OPTIONS)
BIG_SQL = "SELECT event_id FROM coil_events"
NARROW_SQL = "SELECT event_id FROM coil_events WHERE event_time >= DATE '2026-11-19'"
GO_AHEAD = tool_use(
    "t1",
    "request_go_ahead",
    sql=BIG_SQL,
    reason="Every coil event is needed.",
    narrower_sql=NARROW_SQL,
    narrower_label="Last 30 days only",
)
OVER_LIMIT = CheckOutcome(
    status="needs_approval",
    reason="Over the scan limit.",
    final_sql=BIG_SQL,
    sql_hash="h",
    rows_scanned_estimate=12_000_000,
    estimated_seconds=240.0,
    scan_limit=SCAN_LIMIT,
    tables=["coil_events"],
    approved=False,
    run_id=uuid.uuid4(),
)


def tool_use_msg(*blocks) -> object:
    return msg(*blocks, stop_reason="tool_use")


async def paused_on_clarify(make_agent, *then):
    """A turn paused on ASK (with search_schema run alongside it); `then` is what the model says after the resume."""
    s = await make_agent(
        [tool_use_msg(ASK, tool_use("t2", "search_schema", terms=["scrap"])), *then]
    )
    result = await s.agent.first_turn(s.cid, QUESTION, s.tctx, TODAY)
    assert result.status == "paused"
    return s


async def paused_on_go_ahead(make_agent, *then):
    s = await make_agent(
        [tool_use_msg(GO_AHEAD), *then], check_outcomes={BIG_SQL: OVER_LIMIT}
    )
    result = await s.agent.first_turn(s.cid, QUESTION, s.tctx, TODAY)
    assert result.status == "paused"
    return s


def results_in(message: dict) -> list[dict]:
    return [b for b in message["content"] if b["type"] == "tool_result"]


async def test_ask_user_pauses_and_still_runs_the_other_calls(make_agent):
    s = await paused_on_clarify(make_agent)

    row = await s.store.get(s.cid)
    assert row.status == "awaiting_clarification"
    events = await events_of(s)
    requested = [e for e in events if e.type == "clarify.requested"]
    assert (
        len(requested) == 1 and events[-1] is requested[0]
    )  # last, after the other call's step
    assert requested[0].payload == {
        "question": "Which scrap do you mean?",
        "options": OPTIONS,
    }
    assert len(await s.store.load_messages(s.cid)) == 2
    assert row.pending["tool_use_id"] == "t1" and row.pending["order"] == ["t1", "t2"]
    assert list(row.pending["results"]) == ["t2"]
    assert row.pending["results"]["t2"]["type"] == "tool_result"


async def test_resuming_with_a_choice_answers_with_results_in_the_original_order(
    make_agent,
):
    s = await paused_on_clarify(
        make_agent,
        tool_use_msg(tool_use("t3", "run_sql", sql=SQL)),
        answer_msg(GOOD_ANSWER),
    )
    s.tctx.service.run_outcomes[SQL] = ran()

    result = await s.agent.resume(
        s.cid, ResumeReply(choice="Coil scrap by weight"), s.tctx
    )

    assert result.status == "answered"
    tool_results = results_in((await s.store.load_messages(s.cid))[2])
    assert [b["tool_use_id"] for b in tool_results] == ["t1", "t2"]
    assert json.loads(tool_results[0]["content"]) == {
        "choice": "Coil scrap by weight",
        "detail": "Tonnes of scrapped coil",
    }
    step = next(
        e.payload
        for e in await events_of(s)
        if e.type == "step.finished" and e.payload["step_id"] == "t1"
    )
    assert step == {
        "step_id": "t1",
        "kind": "clarify",
        "label": "You picked · Coil scrap by weight",
    }


async def test_resuming_with_a_typed_reply(make_agent):
    s = await paused_on_clarify(make_agent, answer_msg(NO_RESULT_ANSWER))

    result = await s.agent.resume(
        s.cid, ResumeReply(typed_reply="Scrap by coil count"), s.tctx
    )

    assert result.status == "answered"
    first = results_in((await s.store.load_messages(s.cid))[2])[0]
    assert json.loads(first["content"]) == {"typed_reply": "Scrap by coil count"}
    labels = [
        e.payload["label"] for e in await events_of(s) if e.type == "step.finished"
    ]
    assert "You replied" in labels


async def test_only_one_of_two_resumes_goes_through(make_agent):
    s = await paused_on_clarify(make_agent, answer_msg(NO_RESULT_ANSWER))
    reply = ResumeReply(choice="Scrap rate")

    results = await asyncio.gather(
        s.agent.resume(s.cid, reply, s.tctx),
        s.agent.resume(s.cid, reply, s.tctx),
        return_exceptions=True,
    )

    assert [r.status for r in results if not isinstance(r, Exception)] == ["answered"]
    assert [type(r) for r in results if isinstance(r, Exception)] == [ConversationBusy]
    messages = await s.store.load_messages(s.cid)
    ask_results = [
        b for m in messages for b in results_in(m) if b["tool_use_id"] == "t1"
    ]
    assert len(ask_results) == 1


async def test_resuming_an_answered_conversation_is_refused(make_agent):
    s = await make_agent([answer_msg(NO_RESULT_ANSWER)])
    await s.agent.first_turn(s.cid, QUESTION, s.tctx, TODAY)

    with pytest.raises(ConversationBusy):
        await s.agent.resume(s.cid, ResumeReply(choice="Scrap rate"), s.tctx)


@pytest.mark.parametrize(
    "reply",
    [
        ResumeReply(decision="run"),
        ResumeReply(choice="Not an option"),
        ResumeReply(typed_reply="   "),
        ResumeReply(choice="Scrap rate", typed_reply="Scrap rate"),
        ResumeReply(),
    ],
)
async def test_a_bad_clarify_reply_leaves_the_pause_intact(make_agent, reply):
    s = await paused_on_clarify(make_agent)
    before = (await s.store.get(s.cid)).pending

    with pytest.raises(ResumeInvalid):
        await s.agent.prepare_resume(s.cid, reply, s.tctx)

    row = await s.store.get(s.cid)
    assert (row.status, row.pending) == ("awaiting_clarification", before)


@pytest.mark.parametrize(
    "reply",
    [
        ResumeReply(),
        ResumeReply(choice="Scrap rate"),
        ResumeReply(decision="run", typed_reply="ok"),
    ],
)
async def test_a_bad_go_ahead_reply_leaves_the_pause_intact(make_agent, reply):
    s = await paused_on_go_ahead(make_agent)

    with pytest.raises(ResumeInvalid):
        await s.agent.prepare_resume(s.cid, reply, s.tctx)

    assert (await s.store.get(s.cid)).status == "awaiting_approval"


async def test_a_second_pausing_call_is_skipped(make_agent):
    second = tool_use(
        "t2",
        "request_go_ahead",
        sql=BIG_SQL,
        reason="r",
        narrower_sql=NARROW_SQL,
        narrower_label="n",
    )
    s = await make_agent([tool_use_msg(ASK, second), answer_msg(NO_RESULT_ANSWER)])
    await s.agent.first_turn(s.cid, QUESTION, s.tctx, TODAY)

    await s.agent.resume(s.cid, ResumeReply(choice="Scrap rate"), s.tctx)

    skipped = results_in((await s.store.load_messages(s.cid))[2])[1]
    assert skipped["tool_use_id"] == "t2" and skipped["is_error"] is True
    assert "Skipped: ask one thing at a time." in skipped["content"]


async def test_ask_user_without_two_to_four_options_is_a_tool_error(make_agent):
    one_option = tool_use(
        "t1", "ask_user", question="Which scrap?", options=OPTIONS[:1]
    )
    s = await make_agent([tool_use_msg(one_option), answer_msg(NO_RESULT_ANSWER)])

    result = await s.agent.first_turn(s.cid, QUESTION, s.tctx, TODAY)

    assert result.status == "answered"
    [tool_result] = results_in(s.client.requests[1]["messages"][-1])
    assert tool_result["is_error"] is True


async def test_go_ahead_over_the_limit_asks_for_approval(make_agent):
    s = await paused_on_go_ahead(make_agent)

    assert (await s.store.get(s.cid)).status == "awaiting_approval"
    requested = (await events_of(s))[-1]
    assert requested.type == "approval.requested"
    assert requested.payload == {
        "sql": BIG_SQL,
        "reason": "Every coil event is needed.",
        "rows_scanned_estimate": 12_000_000,
        "scan_limit": SCAN_LIMIT,
        "estimated_time": "about 4 minutes",
        "tables": ["coil_events"],
        "narrower": {
            "label": "Last 30 days only",
            "sql": NARROW_SQL,
            "rows_scanned_estimate": 100,
        },
    }


async def test_go_ahead_run_records_the_approval_once(make_agent):
    s = await paused_on_go_ahead(make_agent, answer_msg(NO_RESULT_ANSWER))

    result = await s.agent.resume(s.cid, ResumeReply(decision="run"), s.tctx)

    assert result.status == "answered"
    assert s.tctx.service.approvals == [(BIG_SQL, s.user_id)]
    content = json.loads(
        results_in((await s.store.load_messages(s.cid))[2])[0]["content"]
    )
    assert content["decision"] == "run"


@pytest.mark.parametrize(
    ("decision", "content", "label"),
    [
        (
            "narrower",
            {"decision": "narrower", "sql": NARROW_SQL},
            "Go-ahead · narrower",
        ),
        ("cancel", {"decision": "cancel"}, "Go-ahead · cancelled"),
    ],
)
async def test_go_ahead_narrower_or_cancel(make_agent, decision, content, label):
    s = await paused_on_go_ahead(make_agent, answer_msg(NO_RESULT_ANSWER))

    result = await s.agent.resume(s.cid, ResumeReply(decision=decision), s.tctx)

    assert result.status == "answered"
    assert s.tctx.service.approvals == []
    assert (
        json.loads(results_in((await s.store.load_messages(s.cid))[2])[0]["content"])
        == content
    )
    step = next(e.payload for e in await events_of(s) if e.type == "step.finished")
    assert step == {"step_id": "t1", "kind": "approval", "label": label}


async def test_go_ahead_within_the_limit_doesnt_pause(make_agent):
    s = await make_agent([tool_use_msg(GO_AHEAD), answer_msg(NO_RESULT_ANSWER)])

    result = await s.agent.first_turn(s.cid, QUESTION, s.tctx, TODAY)

    assert result.status == "answered"
    [tool_result] = results_in(s.client.requests[1]["messages"][-1])
    assert tool_result["is_error"] is False
    assert "within the scan limit" in tool_result["content"]

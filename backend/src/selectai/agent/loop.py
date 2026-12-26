"""The agent loop: one turn of model calls and tool runs, ending in an answer, a pause or a failure.

Each piece of work has a quick part, which the API runs before it replies and which can refuse, and a long part,
which the API runs in the background:
- a question: start_turn (may raise ConversationBusy), then run_turn;
- a reply to a pause: prepare_resume (may raise ConversationBusy or ResumeInvalid), then finish_resume.
The long part never leaves a conversation running: any failure ends the turn as failed, with a fixed message.
"""

import json
import logging
import re
import uuid
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

import anthropic
from pydantic import BaseModel, ValidationError

from selectai.agent import events as ev
from selectai.agent.events import EventBus, TurnEvents
from selectai.agent.gateway import Usage, build_request, call_model, to_param_blocks
from selectai.agent.prompts import build_system, build_user_turn
from selectai.agent.specs import AnswerInvalid, AnswerSpec, validate_answer
from selectai.agent.store import ConversationBusy, ConversationStore
from selectai.agent.streaming import AnswerTextStreamer
from selectai.agent.tool_inputs import AskUserInput, RequestGoAheadInput
from selectai.agent.tools import PAUSING_TOOLS, ToolContext, ToolOutput, execute_tool
from selectai.config import Settings
from selectai.observability.tracing import set_attributes, traced
from selectai.query.estimate import describe_duration

log = logging.getLogger(__name__)

# What the user reads when a turn fails.
SERVICE_DOWN = "The AI service isn't responding right now. Try again in a minute."
WENT_WRONG = "Something went wrong while answering. Try again."
REFUSED = "Select AI couldn't answer this question. Try rephrasing it."
TOO_LONG = "The answer was too long to finish. Try a narrower question."
TOO_MANY_STEPS = "This question needed too many steps. Try a more specific question."
NO_VALID_ANSWER = "Select AI couldn't put its answer together. Try asking again."

# What Claude reads in a tool result.
SKIPPED = "Skipped: ask one thing at a time. Ask again after this is answered."
WITHIN_LIMIT = "This query is within the scan limit; call run_sql."
RUN_APPROVED = "The user approved this exact SQL. Call run_sql with it unchanged."
ALREADY_RAN = "You already have the rows. Reply with the final answer now."

# SQL the model sometimes sends for no reason when it already has its rows, such as "SELECT 1 AS placeholder".
FILLER_SQL = re.compile(r"\s*select\s+1(\s+as\s+\w+)?(\s+where\s+false)?\s*;?\s*", re.IGNORECASE)

# Tools that show a step chip: its kind, and its label while the tool runs. The other tools show none.
STEPS = {
    "search_schema": ("read_schema", "Reading schema"),
    "check_sql": ("check", "Checking it"),
    "run_sql": ("run", "Running it"),
}
STEP_FAILED = "Couldn't run this step"  # only when a tool gives no label, which means its input was invalid
SQL_TOOLS = ("check_sql", "run_sql")
GO_AHEAD_LABELS = {
    "run": "Go-ahead · run",
    "narrower": "Go-ahead · narrower",
    "cancel": "Go-ahead · cancelled",
}
AWAITING = ("awaiting_clarification", "awaiting_approval")


@dataclass
class TurnResult:
    status: Literal["answered", "paused", "failed"]
    answer: AnswerSpec | None
    error: str | None
    usage: Usage


class ResumeReply(BaseModel):
    """The user's reply to a pause: one option or a typed reply for ask_user, a decision for request_go_ahead."""

    choice: str | None = None
    typed_reply: str | None = None
    decision: Literal["run", "narrower", "cancel"] | None = None


class ResumeInvalid(Exception):
    """The reply doesn't fit the pause. The API maps it to 422."""


@dataclass
class PreparedResume:
    conversation_id: uuid.UUID
    pending: dict[str, Any]
    reply: ResumeReply


@dataclass
class _TurnState:
    """What one run of the loop remembers between model calls."""

    # result_id -> column names, for the results made in this run
    results: dict[str, list[str]] = field(default_factory=dict)
    ran: dict[str, str] = field(default_factory=dict)  # SQL -> its result_id, for the same results
    last_sql: str | None = None
    answer_now: bool = False  # it asked again for rows it has, so its next reply has to be the answer
    retried_answer: bool = False
    model_calls: int = 0


@dataclass
class _Pause:
    status: str
    event_type: str
    payload: dict[str, Any]


class Agent:
    def __init__(
        self,
        client: anthropic.AsyncAnthropic,
        settings: Settings,
        store: ConversationStore,
        bus: EventBus,
    ):
        self.client = client
        self.settings = settings
        self.store = store
        self.bus = bus

    async def start_turn(
        self,
        conversation_id: uuid.UUID,
        question: str,
        tctx: ToolContext,
        today: date,
        *,
        first: bool,
    ) -> int:
        """Claim the turn, store the question and announce it. A follow-up raises ConversationBusy while busy."""
        turn = 1 if first else await self.store.begin_turn(conversation_id, question)
        user_turn = build_user_turn(question, today, tctx.query.policy.scan_limit, tctx.query.role)
        await self.store.append_message(
            conversation_id, "user", [{"type": "text", "text": user_turn}]
        )
        events = TurnEvents(self.store, self.bus, conversation_id, turn)
        await events.emit(ev.TURN_STARTED, {"turn": turn, "question": question})
        return turn

    async def run_turn(
        self, conversation_id: uuid.UUID, tctx: ToolContext
    ) -> TurnResult:
        return await self._run(conversation_id, tctx)

    async def first_turn(
        self, conversation_id: uuid.UUID, question: str, tctx: ToolContext, today: date
    ) -> TurnResult:
        await self.start_turn(conversation_id, question, tctx, today, first=True)
        return await self.run_turn(conversation_id, tctx)

    async def follow_up(
        self, conversation_id: uuid.UUID, question: str, tctx: ToolContext, today: date
    ) -> TurnResult:
        await self.start_turn(conversation_id, question, tctx, today, first=False)
        return await self.run_turn(conversation_id, tctx)

    async def prepare_resume(
        self, conversation_id: uuid.UUID, reply: ResumeReply, tctx: ToolContext
    ) -> PreparedResume:
        """Claim a paused turn for this reply. The reply is checked first, so a bad one leaves the pause as it was."""
        row = await self.store.get(conversation_id)
        if row is None or row.status not in AWAITING:
            raise ConversationBusy(conversation_id)
        _check_reply(row.status, row.pending, reply)
        pending = await self.store.take_pending(conversation_id, row.status)
        if pending is None:
            raise ConversationBusy(conversation_id)  # another reply claimed it first
        return PreparedResume(conversation_id, pending, reply)

    async def finish_resume(self, p: PreparedResume, tctx: ToolContext) -> TurnResult:
        return await self._run(p.conversation_id, tctx, p)

    async def resume(
        self, conversation_id: uuid.UUID, reply: ResumeReply, tctx: ToolContext
    ) -> TurnResult:
        return await self.finish_resume(
            await self.prepare_resume(conversation_id, reply, tctx), tctx
        )

    async def _run(
        self,
        conversation_id: uuid.UUID,
        tctx: ToolContext,
        resume: PreparedResume | None = None,
    ) -> TurnResult:
        """Run the turn to its end. Every failure becomes a failed turn, never an exception."""
        row = await self.store.get(conversation_id)
        events = TurnEvents(self.store, self.bus, conversation_id, row.turn)
        usage, state = Usage(), _TurnState()
        with traced(
            "agent.turn",
            conversation_id=str(conversation_id),
            turn=row.turn,
            connection_id=row.connection_id,
        ) as span:
            try:
                if resume is not None:
                    await self._answer_paused_call(resume, tctx, events)
                result = await self._loop(tctx, events, usage, state)
            except anthropic.APIError:
                result = await self._fail(events, usage, SERVICE_DOWN)
            except Exception:
                log.exception(
                    "Turn %s of conversation %s failed", row.turn, conversation_id
                )
                result = await self._fail(events, usage, WENT_WRONG)
            set_attributes(
                span,
                status=result.status,
                model_calls=state.model_calls,
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                cache_read_tokens=usage.cache_read_input_tokens,
                cache_write_tokens=usage.cache_creation_input_tokens,
                cost_usd=usage.cost_usd(self.settings),
            )
            return result

    async def _loop(
        self, tctx: ToolContext, events: TurnEvents, usage: Usage, state: _TurnState
    ) -> TurnResult:
        cid = events.conversation_id
        system = build_system(tctx.query.catalog)

        for _ in range(self.settings.agent_max_model_calls):
            request = build_request(
                system, await self.store.load_messages(cid), self.settings, state.answer_now
            )
            response = await self._call_model(request, state, events)
            # Stored before any tool runs and never edited: the history only grows, which keeps the cache valid.
            await self.store.append_message(
                cid, "assistant", to_param_blocks(response.content)
            )
            usage.add(response.usage)

            if response.stop_reason == "tool_use":
                if await self._tool_calls(response, tctx, events, state):
                    return TurnResult("paused", None, None, usage)
            elif response.stop_reason == "end_turn":
                result = await self._final_answer(response, events, usage, state)
                if result is not None:
                    return result
            elif response.stop_reason == "refusal":
                return await self._fail(events, usage, REFUSED)
            elif response.stop_reason == "max_tokens":
                return await self._fail(events, usage, TOO_LONG)
            else:
                log.warning(
                    "Unexpected stop reason %r in conversation %s",
                    response.stop_reason,
                    cid,
                )
                return await self._fail(events, usage, WENT_WRONG)

        return await self._fail(events, usage, TOO_MANY_STEPS)

    async def _tool_calls(
        self, response: Any, tctx: ToolContext, events: TurnEvents, state: _TurnState
    ) -> bool:
        """Run the response's tool calls in order. Returns True when one of them paused the turn.

        The first ask_user or request_go_ahead may pause; any later one in the same response is skipped. Every
        other call still runs, except SQL that already gave its rows, and filler once there are rows. If the model
        had seen those rows, its next reply can only be the answer. Without a pause, all results go back in one
        message; with one, they wait in pending.
        """
        seen = dict(state.ran)  # the rows it had when it wrote this response
        results: dict[str, dict] = {}  # tool_use_id -> tool_result block
        order: list[str] = []
        pausing_call, pause = None, None
        for block in response.content:
            if block.type != "tool_use":
                continue
            order.append(block.id)
            if block.name in PAUSING_TOOLS:
                if pausing_call is not None:
                    results[block.id] = _tool_result(
                        block.id, json.dumps({"error": SKIPPED}), True
                    )
                    continue
                pausing_call = block
                with traced("agent.tool", name=block.name) as span:
                    outcome = await self._pausing_tool(block, tctx)
                    span.set_attribute(
                        "is_error", isinstance(outcome, ToolOutput) and outcome.is_error
                    )
                if isinstance(outcome, _Pause):
                    pause = outcome
                else:
                    results[block.id] = _tool_result(
                        block.id, outcome.content, outcome.is_error
                    )
                continue
            sql = str(block.input.get("sql"))
            filler = FILLER_SQL.fullmatch(sql) is not None
            if block.name in SQL_TOOLS and (sql in state.ran or (filler and seen)):
                repeat = {"message": ALREADY_RAN}
                if sql in state.ran:
                    repeat["result_id"] = state.ran[sql]
                results[block.id] = _tool_result(block.id, json.dumps(repeat), False)
                state.answer_now |= bool(seen) and (filler or sql in seen)
                continue
            await self._wrote_sql(block, events, state)
            output = await self._run_tool(block, tctx, events)
            if output.result is not None:
                if not filler:
                    state.ran[sql] = output.result.result_id
                state.results[output.result.result_id] = [
                    c.name for c in output.result.columns
                ]
            results[block.id] = _tool_result(block.id, output.content, output.is_error)

        cid = events.conversation_id
        if pause is None:
            await self.store.append_message(cid, "user", [results[i] for i in order])
            return False
        # The request comes after every other call's steps, so the page ends up waiting on the user.
        await events.emit(pause.event_type, pause.payload)
        pending = {
            "tool_use_id": pausing_call.id,
            "tool_name": pausing_call.name,
            "input": pausing_call.input,
            "order": order,
            "results": results,
        }
        await self.store.pause(cid, pause.status, pending)
        return True

    async def _pausing_tool(self, block: Any, tctx: ToolContext) -> _Pause | ToolOutput:
        """ask_user or request_go_ahead: a pause, or an ordinary result when there's nothing to ask."""
        model = AskUserInput if block.name == "ask_user" else RequestGoAheadInput
        try:
            args = model.model_validate(block.input)
        except ValidationError as e:
            return _error_output(
                f"Invalid input for {block.name}. {e.errors()[0]['msg']}"
            )

        if block.name == "ask_user":
            if not 2 <= len(args.options) <= 4:
                return _error_output(
                    "ask_user needs 2 to 4 options. Ask again with 2 to 4, or answer without asking."
                )
            payload = {
                "question": args.question,
                "options": [o.model_dump() for o in args.options],
            }
            return _Pause("awaiting_clarification", ev.CLARIFY_REQUESTED, payload)

        main = await tctx.service.check(tctx.query, args.sql)
        narrower = await tctx.service.check(tctx.query, args.narrower_sql)
        if main.status == "rejected":
            return _error_output(main.reason or "The query was rejected.")
        if main.status != "needs_approval":
            return ToolOutput(json.dumps({"message": WITHIN_LIMIT}), False, None, None)
        payload = {
            "sql": args.sql,
            "reason": args.reason,
            "rows_scanned_estimate": main.rows_scanned_estimate,
            "scan_limit": main.scan_limit,
            "estimated_time": describe_duration(main.estimated_seconds)
            if main.estimated_seconds is not None
            else None,
            "tables": main.tables,
            "narrower": {
                "label": args.narrower_label,
                "sql": args.narrower_sql,
                "rows_scanned_estimate": narrower.rows_scanned_estimate,
            },
        }
        return _Pause("awaiting_approval", ev.APPROVAL_REQUESTED, payload)

    async def _answer_paused_call(
        self, p: PreparedResume, tctx: ToolContext, events: TurnEvents
    ) -> None:
        """Turn the user's reply into the paused call's result, and store every result of that response in order."""
        pending, reply, call = p.pending, p.reply, p.pending["input"]
        if pending["tool_name"] == "ask_user":
            kind = "clarify"
            if reply.choice is not None:
                option = next(o for o in call["options"] if o["label"] == reply.choice)
                content = {"choice": option["label"], "detail": option["detail"]}
                label = f"You picked · {option['label']}"
            else:
                content, label = {"typed_reply": reply.typed_reply}, "You replied"
        else:
            kind = "approval"
            if reply.decision == "run":
                await tctx.service.record_approval(
                    tctx.query, call["sql"], approved_by=tctx.query.user_id
                )
                content = {"decision": "run", "note": RUN_APPROVED}
            elif reply.decision == "narrower":
                content = {"decision": "narrower", "sql": call["narrower_sql"]}
            else:
                content = {"decision": "cancel"}
            label = GO_AHEAD_LABELS[reply.decision]

        call_id = pending["tool_use_id"]
        await self._step(events, ev.STEP_FINISHED, call_id, kind, label)
        results = {
            **pending["results"],
            call_id: _tool_result(call_id, json.dumps(content), False),
        }
        await self.store.append_message(
            p.conversation_id, "user", [results[i] for i in pending["order"]]
        )

    async def _wrote_sql(
        self, block: Any, events: TurnEvents, state: _TurnState
    ) -> None:
        """Show a "Wrote SQL" step before the first check_sql or run_sql of SQL not seen yet in this run."""
        sql = block.input.get("sql") if block.name in SQL_TOOLS else None
        if sql is None or sql == state.last_sql:
            return
        state.last_sql = sql
        await self._step(
            events, ev.STEP_STARTED, f"write-{block.id}", "write_sql", "Writing SQL"
        )
        await self._step(
            events, ev.STEP_FINISHED, f"write-{block.id}", "write_sql", "Wrote SQL"
        )

    async def _run_tool(
        self, block: Any, tctx: ToolContext, events: TurnEvents
    ) -> ToolOutput:
        """Run one non-pausing tool call. A tool with a step chip is announced first and labelled when it's done."""
        step = STEPS.get(block.name)
        with traced("agent.tool", name=block.name) as span:
            if step is not None:
                await self._step(events, ev.STEP_STARTED, block.id, step[0], step[1])
            output = await execute_tool(block.name, block.input, tctx)
            if step is not None:
                await self._step(
                    events,
                    ev.STEP_FINISHED,
                    block.id,
                    step[0],
                    output.step_label or STEP_FAILED,
                )
            set_attributes(span, is_error=output.is_error, label=output.step_label)
            return output

    async def _call_model(
        self, request: dict, state: _TurnState, events: TurnEvents
    ) -> Any:
        """One model call, traced with the model that answered, why it stopped and the tokens it used.

        While Claude writes an answer, its text goes out live as answer.delta events, which are never stored.
        """
        state.model_calls += 1
        streamer = AnswerTextStreamer()

        async def on_event(event: Any) -> None:
            if event.type == "content_block_delta" and event.delta.type == "text_delta":
                text = streamer.feed(event.delta.text)
                if text:
                    await events.emit_transient(ev.ANSWER_DELTA, {"text": text})

        with traced("agent.model_call", model=self.settings.agent_model) as span:
            response = await call_model(self.client, request, on_event)
            u = response.usage
            set_attributes(
                span,
                model=response.model,
                stop_reason=response.stop_reason,
                input_tokens=u.input_tokens,
                output_tokens=u.output_tokens,
                cache_read_tokens=u.cache_read_input_tokens,
                cache_write_tokens=u.cache_creation_input_tokens,
            )
            return response

    async def _final_answer(
        self, response: Any, events: TurnEvents, usage: Usage, state: _TurnState
    ) -> TurnResult | None:
        """Check the final answer. None means it was invalid for the first time, and Claude has been asked again."""
        cid = events.conversation_id
        final_text = next(
            (b.text for b in reversed(response.content) if b.type == "text"), ""
        )
        try:
            answer = validate_answer(
                final_text, await self.store.results_for(cid) | state.results
            )
        except AnswerInvalid as e:
            if state.retried_answer:
                return await self._fail(events, usage, NO_VALID_ANSWER)
            state.retried_answer = True
            retry = f"Your final answer was not valid: {e}. Reply again with a valid answer."
            await self.store.append_message(
                cid, "user", [{"type": "text", "text": retry}]
            )
            return None
        return await self._answer(events, usage, answer)

    async def _step(
        self, events: TurnEvents, event_type: str, step_id: str, kind: str, label: str
    ) -> None:
        await events.emit(
            event_type, {"step_id": step_id, "kind": kind, "label": label}
        )

    async def _answer(
        self, events: TurnEvents, usage: Usage, answer: AnswerSpec
    ) -> TurnResult:
        query = (
            await self.store.query_details(answer.result_id)
            if answer.result_id
            else None
        )
        answer_dict = answer.model_dump(mode="json")
        # The event goes before the status: whoever sees the conversation answered can already replay the answer.
        await events.emit(
            ev.ANSWER_COMPLETED,
            {"answer": answer_dict, "result_id": answer.result_id, "query": query},
        )
        await self.store.finish(events.conversation_id, answer_dict, answer.title)
        return TurnResult("answered", answer, None, usage)

    async def _fail(self, events: TurnEvents, usage: Usage, message: str) -> TurnResult:
        # The event goes before the status, for the same reason as in _answer.
        await events.emit(ev.ERROR, {"message": message})
        await self.store.fail(events.conversation_id, message)
        return TurnResult("failed", None, message, usage)


def _check_reply(status: str, pending: dict[str, Any], reply: ResumeReply) -> None:
    """Raise ResumeInvalid unless the reply fits the pause."""
    if status == "awaiting_clarification":
        if reply.decision is not None or (reply.choice is None) == (
            reply.typed_reply is None
        ):
            raise ResumeInvalid("Pick one of the options or type a reply.")
        if reply.choice is not None and reply.choice not in [
            o["label"] for o in pending["input"]["options"]
        ]:
            raise ResumeInvalid("That isn't one of the options.")
        if reply.typed_reply is not None and not reply.typed_reply.strip():
            raise ResumeInvalid("The reply is empty.")
    elif (
        reply.decision is None
        or reply.choice is not None
        or reply.typed_reply is not None
    ):
        raise ResumeInvalid("Choose run, narrower or cancel.")


def _tool_result(tool_use_id: str, content: str, is_error: bool) -> dict:
    return {
        "type": "tool_result",
        "tool_use_id": tool_use_id,
        "content": content,
        "is_error": is_error,
    }


def _error_output(message: str) -> ToolOutput:
    return ToolOutput(json.dumps({"error": message}), True, None, None)

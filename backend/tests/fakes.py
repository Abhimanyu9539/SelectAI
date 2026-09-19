"""Stand-ins for the services the agent calls: the model client and the query service."""

import asyncio
import copy
import uuid
from collections.abc import Callable
from types import SimpleNamespace

import anthropic

from selectai.query.results import QueryResult
from selectai.query.service import CheckOutcome, QueryContext, RunOutcome


def msg(*blocks: dict, stop_reason: str) -> anthropic.types.Message:
    """A model response holding these content blocks (given as dicts), with 10 input and 5 output tokens."""
    return anthropic.types.Message.model_validate(
        {
            "id": "msg_fake",
            "type": "message",
            "role": "assistant",
            "model": "fake-model",
            "content": list(blocks),
            "stop_reason": stop_reason,
            "stop_sequence": None,
            "usage": {"input_tokens": 10, "output_tokens": 5},
        }
    )


ScriptItem = (
    anthropic.types.Message | Exception | Callable[[dict], anthropic.types.Message]
)


class FakeAnthropic:
    """Stands in for anthropic.AsyncAnthropic. Each messages.stream call takes the next scripted item.

    The stream yields no events; get_final_message() returns the item, or raises it if it's an exception.
    A callable item is called with the request's keyword arguments and gives the response (for example, an
    answer that names the result_id run_sql returned). With a `gate`, every response waits until it is set.
    `requests` records the keyword arguments of every call.
    """

    def __init__(self, script: list[ScriptItem], gate: asyncio.Event | None = None):
        self.script = list(script)
        self.gate = gate
        self.requests: list[dict] = []
        self.messages = SimpleNamespace(stream=self._stream)

    def _stream(self, **kw) -> "_FakeStream":
        self.requests.append(copy.deepcopy(kw))
        item = self.script.pop(0)
        if callable(item):
            item = item(kw)
        return _FakeStream(item, self.gate)


class _FakeStream:
    def __init__(
        self, item: anthropic.types.Message | Exception, gate: asyncio.Event | None
    ):
        self.item = item
        self.gate = gate

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def __aiter__(self):
        return self

    async def __anext__(self):
        raise StopAsyncIteration

    async def get_final_message(self) -> anthropic.types.Message:
        if self.gate is not None:
            await self.gate.wait()
        if isinstance(self.item, Exception):
            raise self.item
        return self.item


class FakeQueryService:
    """Answers check and run from scripted outcomes keyed by SQL; any other SQL gets an `ok` outcome.

    `calls` records every ("check" | "run", sql) in order; `approvals` records every (sql, approved_by).
    """

    def __init__(
        self,
        check_outcomes: dict[str, CheckOutcome] | None = None,
        run_outcomes: dict[str, RunOutcome] | None = None,
    ):
        self.check_outcomes = check_outcomes or {}
        self.run_outcomes = run_outcomes or {}
        self.calls: list[tuple[str, str]] = []
        self.approvals: list[tuple[str, uuid.UUID]] = []

    async def check(self, ctx: QueryContext, sql: str) -> CheckOutcome:
        self.calls.append(("check", sql))
        if sql in self.check_outcomes:
            return self.check_outcomes[sql]
        return CheckOutcome(
            status="ok",
            reason=None,
            final_sql=sql,
            sql_hash="fake-hash",
            rows_scanned_estimate=100,
            estimated_seconds=0.1,
            scan_limit=ctx.policy.scan_limit,
            tables=[],
            approved=False,
            run_id=uuid.uuid4(),
        )

    async def run(self, ctx: QueryContext, sql: str) -> RunOutcome:
        self.calls.append(("run", sql))
        if sql in self.run_outcomes:
            return self.run_outcomes[sql]
        result = QueryResult(
            result_id=str(uuid.uuid4()),
            columns=[],
            rows=[],
            truncated=False,
            duration_s=0.01,
        )
        return RunOutcome(
            status="ok",
            reason=None,
            final_sql=sql,
            rows_scanned_estimate=100,
            result=result,
            run_id=uuid.uuid4(),
        )

    async def record_approval(
        self, ctx: QueryContext, sql: str, approved_by: uuid.UUID
    ) -> uuid.UUID:
        self.approvals.append((sql, approved_by))
        return uuid.uuid4()

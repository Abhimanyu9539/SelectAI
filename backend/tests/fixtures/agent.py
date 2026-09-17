"""What the agent tests share: scripted replies, a query result, and a factory for a conversation with an Agent."""

import json
import uuid
from datetime import date
from types import SimpleNamespace

import anthropic

from selectai.agent.events import EventBus
from selectai.agent.loop import Agent
from selectai.agent.store import ConversationStore
from selectai.agent.tools import ToolContext
from selectai.appdb.models import User
from selectai.appdb.session import session_factory
from selectai.config import get_settings
from selectai.connections.registry import AccessPolicy, get_connection, seed_connections
from selectai.query.results import QueryResult, ResultColumn
from selectai.query.service import QueryContext, RunOutcome
from tests.fakes import FakeAnthropic, FakeQueryService, msg
from tests.fixtures.answers import GOOD_ANSWER
from tests.fixtures.catalog import catalog_from_files

TODAY = date(2026, 12, 19)
QUESTION = "How much did Mill 3 make each day over the last 14 days?"
SQL = "SELECT prod_date, actual_tonnes FROM daily_production ORDER BY prod_date"
OTHER_SQL = "SELECT prod_date, planned_tonnes FROM daily_production ORDER BY prod_date"
SCAN_LIMIT = 5_000_000
# GOOD_ANSWER points at r1, which only exists once run_sql has made it; this one needs no result.
NO_RESULT_ANSWER = {**GOOD_ANSWER, "result_id": None, "chart": None}


def tool_use(id: str, name: str, **input) -> dict:
    return {"type": "tool_use", "id": id, "name": name, "input": input}


def text(t: str) -> dict:
    return {"type": "text", "text": t}


def answer_msg(answer: dict) -> anthropic.types.Message:
    return msg(text(json.dumps(answer)), stop_reason="end_turn")


def ran(
    result_id: str = "r1", status: str = "ok", reason: str | None = None
) -> RunOutcome:
    """run_sql's outcome for SQL: 4 rows in 0.42 s when ok."""
    result = QueryResult(
        result_id=result_id,
        columns=[
            ResultColumn(name="prod_date", type="date"),
            ResultColumn(name="actual_tonnes", type="number"),
        ],
        rows=[
            ["2026-12-05", 2950],
            ["2026-12-06", 1904],
            ["2026-12-07", 3010],
            ["2026-12-08", 2990],
        ],
        truncated=False,
        duration_s=0.42,
    )
    return RunOutcome(
        status=status,
        reason=reason,
        final_sql=SQL,
        rows_scanned_estimate=56,
        result=result if status == "ok" else None,
        run_id=uuid.uuid4(),
    )


def happy_script() -> list:
    """search_schema (after a thinking block), then run_sql, then GOOD_ANSWER. Pair it with run_outcomes={SQL: ran()}."""
    return [
        msg(
            {"type": "thinking", "thinking": "", "signature": "sig-1"},
            tool_use("t1", "search_schema", terms=["mill", "production"]),
            stop_reason="tool_use",
        ),
        msg(tool_use("t2", "run_sql", sql=SQL), stop_reason="tool_use"),
        answer_msg(GOOD_ANSWER),
    ]


def without_cache_control(messages: list[dict]) -> list[dict]:
    return [
        {
            **m,
            "content": [
                {k: v for k, v in block.items() if k != "cache_control"}
                for block in m["content"]
            ],
        }
        for m in messages
    ]


async def events_of(s) -> list:
    return await s.store.events_after(s.cid, 0)


async def agent_factory(db):
    """A function make(script, run_outcomes=None, check_outcomes=None, **settings) that starts a new conversation.

    It returns a namespace with agent, client (the FakeAnthropic playing the script), store, cid, user_id and tctx.
    """
    await seed_connections(db, get_settings())
    user = User(email="agent@local.test", name="Agent", password_hash="x", role="admin")
    db.add(user)
    await db.commit()
    store = ConversationStore(session_factory(db.bind))
    connection = await get_connection(db, "plant_db")

    async def make(script, run_outcomes=None, check_outcomes=None, **settings):
        cid = await store.create(user.id, "plant_db", QUESTION)
        ctx = QueryContext(
            user_id=user.id,
            role="admin",
            connection=connection,
            catalog=catalog_from_files("plant_db"),
            policy=AccessPolicy(None, frozenset(), SCAN_LIMIT),
            conversation_id=cid,
        )
        client = FakeAnthropic(script)
        agent = Agent(
            client, get_settings().model_copy(update=settings), store, EventBus()
        )
        service = FakeQueryService(
            check_outcomes=check_outcomes, run_outcomes=run_outcomes
        )
        return SimpleNamespace(
            agent=agent,
            client=client,
            store=store,
            cid=cid,
            user_id=user.id,
            tctx=ToolContext(ctx, service),
        )

    return make

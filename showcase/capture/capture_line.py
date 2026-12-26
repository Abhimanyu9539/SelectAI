"""Captures the run behind "The line" on the showcase page, and writes showcase/site/data/line.json.

    cd backend
    python ../showcase/capture/capture_line.py      # calls the real model: COSTS MONEY (well under $1)

Asks one question that goes over the scan limit, and copies the paused conversation, so that "run", "narrower" and
"cancel" all continue from the same pause. It uses the eval runner's setup: the eval user, a 100,000-row limit and a
fixed today, so no setting of the app changes. Its conversations stay in the eval user's history.

The "run" ending also leaves an approval for its SQL. If the model writes the same SQL in a later capture, that query runs
without a pause: delete the eval user's approval first.
"""

import argparse
import asyncio
import json
import sys
import uuid
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import redis.asyncio as aioredis
from sqlalchemy import select

from selectai.agent import events as ev
from selectai.agent.gateway import make_client
from selectai.agent.loop import ResumeReply
from selectai.agent.tools import ToolContext
from selectai.appdb.models import AgentStep, Conversation, Message
from selectai.appdb.session import make_engine, session_factory
from selectai.config import get_settings
from selectai.evals.run import Env, default_today, make_env

QUESTION = "What was the average coil temperature at each mill, for coils produced in the last 7 days?"
CONNECTION = "plant_db"
SCAN_LIMIT = 100_000
MAX_ATTEMPTS = 5
OUT = Path(__file__).resolve().parents[1] / "site" / "data" / "line.json"

COPIED = {
    Conversation: (
        "user_id",
        "connection_id",
        "title",
        "status",
        "turn",
        "pending",
        "search_doc",
    ),
    Message: ("position", "role", "content"),
    AgentStep: ("turn", "seq", "event_type", "payload"),
}


async def copy_conversation(sf, cid: uuid.UUID) -> uuid.UUID:
    """A second conversation, paused at the same point."""
    async with sf() as session:
        original = await session.get(Conversation, cid)
        copy = Conversation(
            id=uuid.uuid4(), **{f: getattr(original, f) for f in COPIED[Conversation]}
        )
        session.add(copy)
        await session.flush()
        for model, order in ((Message, Message.position), (AgentStep, AgentStep.seq)):
            for row in await session.scalars(
                select(model).where(model.conversation_id == cid).order_by(order)
            ):
                session.add(
                    model(
                        conversation_id=copy.id,
                        **{f: getattr(row, f) for f in COPIED[model]},
                    )
                )
        await session.commit()
        return copy.id


def step_labels(events) -> list[str]:
    return [e.payload["label"] for e in events if e.type == ev.STEP_FINISHED]


async def tool_calls(sf, cid: uuid.UUID) -> list[dict]:
    """What the model sent to the tools and what came back, in order, from the stored messages."""
    calls = []
    async with sf() as session:
        for message in await session.scalars(
            select(Message)
            .where(Message.conversation_id == cid)
            .order_by(Message.position)
        ):
            for block in message.content:
                if block["type"] == "tool_use":
                    calls.append({"model_sends": block["name"], "input": block["input"]})
                elif block["type"] == "tool_result":
                    calls.append(
                        {
                            "app_returns": json.loads(block["content"]),
                            "is_error": block["is_error"],
                        }
                    )
    return calls


async def ask_until_paused(env: Env, usages: list) -> tuple[uuid.UUID, dict, int]:
    """Ask until the narrower query really is under the limit. Returns the conversation, the pause and the attempt."""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        cid = await env.agent.store.create(env.query.user_id, CONNECTION, QUESTION)
        tctx = ToolContext(replace(env.query, conversation_id=cid), env.service)
        turn = await env.agent.first_turn(cid, QUESTION, tctx, env.today)
        usages.append(turn.usage)
        pause = next(
            (
                e.payload
                for e in await env.agent.store.events_after(cid, 0)
                if e.type == ev.APPROVAL_REQUESTED
            ),
            None,
        )
        if (
            pause is None
            or (await env.agent.store.get(cid)).status != "awaiting_approval"
        ):
            print(f"attempt {attempt}: no go-ahead asked ({turn.status})", flush=True)
            continue
        full, narrower = (
            pause["rows_scanned_estimate"],
            pause["narrower"]["rows_scanned_estimate"],
        )
        fits = full > SCAN_LIMIT and narrower is not None and narrower <= SCAN_LIMIT
        print(
            f'attempt {attempt}: {full:,} rows, or {narrower} for "{pause["narrower"]["label"]}": '
            + ("accepted" if fits else "not smaller, asking again"),
            flush=True,
        )
        if fits:
            return cid, pause, attempt
    sys.exit(f"error: no usable pause in {MAX_ATTEMPTS} attempts; nothing written")


async def play(env: Env, cid: uuid.UUID, decision: str, usages: list) -> dict:
    """Give the decision, and return what the page needs of the ending."""
    before = (await env.agent.store.events_after(cid, 0))[-1].seq
    tctx = ToolContext(replace(env.query, conversation_id=cid), env.service)
    turn = await env.agent.resume(cid, ResumeReply(decision=decision), tctx)
    usages.append(turn.usage)
    if turn.status != "answered":
        sys.exit(
            f'error: "{decision}" ended {turn.status}: {turn.error}; nothing written'
        )
    events = await env.agent.store.events_after(cid, before)
    done = next(e.payload for e in events if e.type == ev.ANSWER_COMPLETED)
    if (done["result_id"] is None) != (decision == "cancel"):
        sys.exit(f'error: "{decision}" has result {done["result_id"]}; nothing written')
    result = await env.results.get(done["result_id"]) if done["result_id"] else None
    return {
        "steps": step_labels(events),
        "answer": done["answer"],
        "query": done["query"],
        "rows": {"columns": [c.name for c in result.columns], "rows": result.rows}
        if result
        else None,
    }


async def main() -> None:
    settings = get_settings()
    today = default_today(Path(settings.generated_dir) / "small" / "build.json")
    engine = make_engine(settings.app_db_url)
    redis = aioredis.from_url(settings.redis_url)
    usages: list = []
    try:
        sf = session_factory(engine)
        env = await make_env(
            sf, settings, redis, make_client(settings), CONNECTION, today, SCAN_LIMIT
        )
        cid, pause, attempts = await ask_until_paused(env, usages)
        steps_before = step_labels(await env.agent.store.events_after(cid, 0))
        # Both copies are made before any reply, so all three endings start from the same pause.
        paused = {
            "run": cid,
            "narrower": await copy_conversation(sf, cid),
            "cancel": await copy_conversation(sf, cid),
        }
        endings = {
            decision: await play(env, c, decision, usages)
            for decision, c in paused.items()
        }
        run_tool_calls = await tool_calls(sf, paused["run"])
    finally:
        await redis.aclose()
        await engine.dispose()
        cost = sum(u.cost_usd(settings) for u in usages)
        print(
            f"cost ${cost:.2f} at the app's price settings (Opus 5.5 prices, about twice the real cost)"
        )

    capture = {
        "captured_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "model": settings.agent_model,
        "today": today.isoformat(),
        "scan_limit": SCAN_LIMIT,
        "normal_scan_limit": settings.default_scan_limit,
        "attempts": attempts,
        "question": QUESTION,
        "pause": pause,
        "steps_before": steps_before,
        "endings": endings,
        "run_tool_calls": run_tool_calls,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(
        json.dumps(capture, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    for decision, ending in endings.items():
        print(f"\n{decision}: {ending['answer']['answer']}")
    print(f"\nwrote {OUT}")


if __name__ == "__main__":
    argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    ).parse_args()
    # psycopg's async mode needs a selector event loop; Windows defaults to Proactor.
    asyncio.run(main(), loop_factory=asyncio.SelectorEventLoop)

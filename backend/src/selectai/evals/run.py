"""python -m selectai.evals.run --connection plant_db|quality_db|all [--today YYYY-MM-DD] [--scan-limit 100000]
                                [--only id1,id2] [--limit N] [--references-only] [--no-examples]

Asks the agent every question in evals/questions/<connection>.yaml, one at a time, and grades each answer against
the case's reference SQL, or the chart its follow-up asks for. Writes
evals/reports/<YYYYMMDD-HHMM>-<connection>.json, prints a table, and exits 1 when accuracy is under the 80% gate.
--references-only runs only the reference SQL, which costs nothing. --no-examples leaves the verified examples out of
the prompt, to compare.
"""

import argparse
import asyncio
import json
import secrets
import statistics
import sys
import time
import uuid
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime, timedelta
from pathlib import Path

import redis.asyncio as aioredis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from selectai.agent.events import EventBus
from selectai.agent.gateway import make_client
from selectai.agent.loop import Agent, ResumeInvalid, TurnResult
from selectai.agent.store import ConversationStore
from selectai.agent.tools import ToolContext
from selectai.appdb.accounts import create_user
from selectai.appdb.models import User
from selectai.appdb.session import make_engine, session_factory
from selectai.catalog.catalog import load_catalog
from selectai.config import REPO_ROOT, Settings, get_settings
from selectai.connections.registry import get_connection, get_policy
from selectai.evals.format import EvalCase, load_cases
from selectai.evals.grade import Grade, grade_chart, grade_no_data, grade_result
from selectai.query.dispatch import InlineDispatcher, run_query
from selectai.query.results import QueryResult
from selectai.query.runner import QueryFailed, QueryTimeout
from selectai.query.service import QueryContext, QueryService
from selectai.query.store import ResultStore

QUESTIONS_DIR = REPO_ROOT / "evals" / "questions"
REPORTS_DIR = REPO_ROOT / "evals" / "reports"
CONNECTIONS = ("plant_db", "quality_db")
EVAL_EMAIL = "eval@local.test"
PAUSE_KINDS = {"awaiting_clarification": "clarify", "awaiting_approval": "approval"}
ROW = "{:<12} {:<12} {:<4} {:>7} {:>9} {:>5}  {}"


@dataclass
class CaseResult:
    id: str
    category: str
    passed: bool
    reason: str
    duration_s: float
    cost_usd: float
    model_calls: int
    pause_ok: bool | None = None  # None: no pause was expected, and none happened


@dataclass
class Env:
    """What every case of one connection runs with. Each case gets its own conversation."""

    agent: Agent
    results: ResultStore
    service: QueryService
    query: QueryContext  # conversation_id is None here
    today: date


def summarize(results: list[CaseResult]) -> dict:
    total_cost = sum(r.cost_usd for r in results)
    categories = dict.fromkeys(r.category for r in results)  # in the order they first appear
    pauses = [r.pause_ok for r in results if r.pause_ok is not None]
    return {
        **_counts(results),
        "by_category": {c: _counts([r for r in results if r.category == c]) for c in categories},
        "total_cost_usd": round(total_cost, 6),
        "avg_cost_usd": round(total_cost / len(results), 6) if results else 0.0,
        "median_latency_s": statistics.median(r.duration_s for r in results) if results else 0.0,
        "pause_correct": {"total": len(pauses), "correct": sum(pauses)},
    }


def _counts(results: list[CaseResult]) -> dict:
    passed = sum(r.passed for r in results)
    return {
        "total": len(results),
        "passed": passed,
        "accuracy": passed / len(results) if results else 0.0,
    }


def exit_code(accuracy: float, gate: float = 0.80) -> int:
    return 0 if accuracy >= gate else 1


def default_today(build_json: Path) -> date:
    """The day after the build's last day of data, so "the last 7 days" ends with the newest data."""
    end_date = json.loads(build_json.read_text(encoding="utf-8"))["end_date"]
    return date.fromisoformat(end_date) + timedelta(days=1)


async def make_env(
    sf: async_sessionmaker[AsyncSession],
    settings: Settings,
    redis: aioredis.Redis,
    client,
    connection_id: str,
    today: date,
    scan_limit: int,
    use_examples: bool = True,
) -> Env:
    """The agent and services for one connection, as the eval user: an admin whose scan limit is scan_limit."""
    settings = settings.model_copy(update={"fixed_today": today})  # the queries' {today} is the agent's today
    results = ResultStore(redis, sf, settings.result_cache_ttl_s)
    service = QueryService(sf, results, settings, InlineDispatcher(sf, settings))
    agent = Agent(client, settings, ConversationStore(sf), EventBus())
    async with sf() as session:
        user_id = await _eval_user_id(session)
        connection = await get_connection(session, connection_id)
        policy = replace(await get_policy(session, user_id, "admin", connection_id), scan_limit=scan_limit)
        catalog = await load_catalog(session, connection_id, policy)
    if not use_examples:
        catalog = replace(catalog, examples=[])
    query = QueryContext(user_id, "admin", connection, catalog, policy, conversation_id=None)
    return Env(agent, results, service, query, today)


async def _eval_user_id(session: AsyncSession) -> uuid.UUID:
    """The eval user's id. The first run creates the user, with a random password nobody needs."""
    user = await session.scalar(select(User).where(User.email == EVAL_EMAIL))
    if user is None:
        user = await create_user(session, EVAL_EMAIL, "Eval", "admin", secrets.token_urlsafe(16))
    return user.id


async def reference_result(env: Env, sql: str) -> QueryResult:
    """The expected result: the reference SQL with {today} filled in, on the read-only URL with the 300 s timeout.

    Raises QueryFailed or QueryTimeout.
    """
    settings = env.service.settings
    return await run_query(
        env.service.session_factory,
        settings,
        env.query.connection.id,
        sql.format(today=env.today.isoformat()),
        settings.approved_timeout_s,
    )


async def run_case(env: Env, case: EvalCase) -> CaseResult:
    start = time.monotonic()
    try:
        expected = await reference_result(env, case.reference_sql) if case.reference_sql else None
    except (QueryFailed, QueryTimeout) as e:
        return CaseResult(case.id, case.category, False, f"reference SQL failed: {e}", 0.0, 0.0, 0)

    store = env.agent.store
    cid = await store.create(env.query.user_id, env.query.connection.id, case.question)
    turns: list[TurnResult] = []
    pauses: list[str] = []
    try:
        grade = await _ask(env, case, cid, expected, turns, pauses)
    except ResumeInvalid as e:  # the case's pause_reply doesn't fit what the agent asked
        grade = Grade(False, f"pause_reply doesn't fit: {e}")

    # Each model call stores exactly one assistant message.
    model_calls = sum(m["role"] == "assistant" for m in await store.load_messages(cid))
    return CaseResult(
        id=case.id,
        category=case.category,
        passed=grade.passed,
        reason=grade.reason,
        duration_s=round(time.monotonic() - start, 2),
        cost_usd=round(sum(t.usage.cost_usd(env.agent.settings) for t in turns), 6),
        model_calls=model_calls,
        pause_ok=pauses == [case.expect_pause] if case.expect_pause or pauses else None,
    )


async def _ask(
    env: Env,
    case: EvalCase,
    cid: uuid.UUID,
    expected: QueryResult | None,
    turns: list[TurnResult],
    pauses: list[str],
) -> Grade:
    """Ask the question, give the case's reply to the pause it expects, ask its follow-ups, and grade the last answer.

    Each turn goes in turns, and the kind of each pause in pauses.
    """
    tctx = ToolContext(replace(env.query, conversation_id=cid), env.service)
    turn = await env.agent.first_turn(cid, case.question, tctx, env.today)
    turns.append(turn)
    if turn.status == "paused":
        pauses.append(await _pause_kind(env, cid))
        if pauses != [case.expect_pause]:
            return Grade(False, f"unexpected {pauses[-1]}")
        if case.grade == "pause_only":
            return Grade(True, "ok")
        turn = await env.agent.resume(cid, case.pause_reply, tctx)
        turns.append(turn)
    elif case.expect_pause and turn.status == "answered":
        return Grade(False, f"expected a {case.expect_pause}")

    previous_result_id = None
    for question in case.then:
        if turn.status != "answered":
            break
        previous_result_id = turn.answer.result_id
        turn = await env.agent.follow_up(cid, question, tctx, env.today)
        turns.append(turn)

    if turn.status == "paused":
        pauses.append(await _pause_kind(env, cid))
        return Grade(False, f"unexpected {pauses[-1]}")
    if turn.status == "failed":
        return Grade(False, turn.error)
    if case.grade == "chart":
        return grade_chart(turn.answer, previous_result_id, case.expect_chart)
    actual = await env.results.get(turn.answer.result_id) if turn.answer.result_id else None
    if case.grade == "no_data":
        return grade_no_data(actual)
    if actual is None:
        return Grade(False, "the answer has no result")
    return grade_result(expected, actual, case.ordered)


async def _pause_kind(env: Env, cid: uuid.UUID) -> str:
    return PAUSE_KINDS[(await env.agent.store.get(cid)).status]


async def _reference_line(env: Env, case: EvalCase) -> str:
    if not case.reference_sql:
        return f"{case.id:<12} no reference SQL"
    try:
        r = await reference_result(env, case.reference_sql)
    except (QueryFailed, QueryTimeout) as e:
        return f"{case.id:<12} FAILED: {e}"
    return f"{case.id:<12} {len(r.rows)} rows" + (" (truncated)" if r.truncated else "")


def _row(r: CaseResult) -> str:
    status = "PASS" if r.passed else "FAIL"
    return ROW.format(
        r.id,
        r.category,
        status,
        f"{r.duration_s:.1f}s",
        f"${r.cost_usd:.4f}",
        r.model_calls,
        r.reason,
    )


def _report(connection: str, results: list[CaseResult]) -> int:
    """Write the report file, print the summary, and return the exit code."""
    summary = summarize(results)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    path = REPORTS_DIR / f"{datetime.now():%Y%m%d-%H%M}-{connection}.json"
    report = {"results": [asdict(r) for r in results], "summary": summary}
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(
        f"\naccuracy {summary['accuracy']:.0%} ({summary['passed']}/{summary['total']}), "
        f"cost ${summary['total_cost_usd']:.2f} (${summary['avg_cost_usd']:.4f} a case), "
        f"median {summary['median_latency_s']:.1f} s, "
        f"pauses right {summary['pause_correct']['correct']}/{summary['pause_correct']['total']}"
    )
    for category, counts in summary["by_category"].items():
        print(f"  {category:<12} {counts['passed']}/{counts['total']}")
    print(f"report: {path}")
    return exit_code(summary["accuracy"])


async def _main(args: argparse.Namespace, settings: Settings, today: date) -> int:
    only = set(args.only.split(",")) if args.only else None
    engine = make_engine(settings.app_db_url)
    redis = aioredis.from_url(settings.redis_url)
    results: list[CaseResult] = []
    try:
        sf, client = session_factory(engine), make_client(settings)
        if not args.references_only:
            print(ROW.format("case", "category", "", "time", "cost", "calls", "reason"))
        for connection_id in CONNECTIONS if args.connection == "all" else [args.connection]:
            cases = load_cases(QUESTIONS_DIR / f"{connection_id}.yaml").cases
            cases = [c for c in cases if only is None or c.id in only][: args.limit]
            env = await make_env(
                sf, settings, redis, client, connection_id, today, args.scan_limit, use_examples=not args.no_examples
            )
            for case in cases:
                if args.references_only:
                    print(await _reference_line(env, case), flush=True)
                else:
                    results.append(await run_case(env, case))
                    print(_row(results[-1]), flush=True)
    finally:
        await redis.aclose()
        await engine.dispose()
    return 0 if args.references_only else _report(args.connection, results)


def main(argv: list[str] | None = None) -> None:
    settings = get_settings()
    parser = argparse.ArgumentParser(prog="python -m selectai.evals.run")
    parser.add_argument("--connection", choices=[*CONNECTIONS, "all"], required=True)
    parser.add_argument(
        "--today",
        type=date.fromisoformat,
        help="the date the agent takes as today (default: the day after the small build's last day)",
    )
    parser.add_argument(
        "--scan-limit",
        type=int,
        default=100_000,
        help="the eval user's scan limit (default 100,000, so the small coil_events table needs a go-ahead)",
    )
    parser.add_argument("--only", help="comma-separated case ids, e.g. plant-001,plant-003")
    parser.add_argument("--limit", type=int, help="only the first N cases of each file")
    parser.add_argument(
        "--references-only",
        action="store_true",
        help="only run the reference SQL and print each case's row count; costs nothing",
    )
    parser.add_argument(
        "--no-examples", action="store_true", help="leave the verified examples out of the prompt, to compare"
    )
    args = parser.parse_args(argv)
    today = args.today or default_today(Path(settings.generated_dir) / "small" / "build.json")
    # psycopg's async mode needs a selector event loop; Windows defaults to Proactor.
    sys.exit(asyncio.run(_main(args, settings, today), loop_factory=asyncio.SelectorEventLoop))


if __name__ == "__main__":
    main()

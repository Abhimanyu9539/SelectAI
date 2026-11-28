"""Direct runs: queries a user runs without the agent, from a saved query or an SQL edit.

A normal run replies with its RunView. An approved large one can take minutes, so it runs in the background and the
page polls GET /query-runs/{run_id}. That is why a direct run always asks (always_ask) when it is over the scan limit:
an earlier approval would make it run for minutes inside the request.
"""

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel

from selectai.api.deps import CurrentUser
from selectai.api.routes.conversations import NO_ACCESS, TURNED_OFF, UNKNOWN_CONNECTION
from selectai.appdb.models import QueryRun
from selectai.connections.registry import NoAccess, UnknownConnection
from selectai.query.context import query_context_for
from selectai.query.estimate import describe_duration
from selectai.query.parse import QueryRejected
from selectai.query.runner import QueryFailed
from selectai.query.service import QueryContext, RunOutcome


class ApprovalView(BaseModel):
    """What the user reads before giving the go-ahead."""

    rows_scanned_estimate: int
    scan_limit: int
    estimated_time: str
    tables: list[str]


class RunView(BaseModel):
    """A run as the page shows it. It never contains SQL, so staff get it as it is."""

    status: Literal["ok", "needs_approval", "rejected", "timeout", "error", "running"]
    reason: str | None = None
    result_id: str | None = None
    rows_returned: int | None = None
    truncated: bool = False
    duration_s: float | None = None
    approval: ApprovalView | None = None


def run_view(o: RunOutcome) -> RunView:
    if o.status == "needs_approval":
        # Without the reason: it tells Claude which tool to call. The approval says the same for the user.
        approval = ApprovalView(
            rows_scanned_estimate=o.rows_scanned_estimate,
            scan_limit=o.scan_limit,
            estimated_time=describe_duration(o.estimated_seconds),
            tables=o.tables,
        )
        return RunView(status=o.status, approval=approval)
    if o.result is None:
        return RunView(status=o.status, reason=o.reason)
    return RunView(
        status=o.status,
        result_id=o.result.result_id,
        rows_returned=len(o.result.rows),
        truncated=o.result.truncated,
        duration_s=o.result.duration_s,
    )


def stored_run_view(run: QueryRun) -> RunView:
    """The same from the query_runs row, for a run that is polled."""
    return RunView(
        status="running" if run.status == "queued" else run.status,
        reason=run.error,
        result_id=str(run.result_id) if run.result_id else None,
        rows_returned=run.rows_returned,
        truncated=run.truncated,
        duration_s=run.duration_s,
    )


async def direct_run_context(
    app_state,
    user: CurrentUser,
    connection_id: str,
    *,
    conversation_id: uuid.UUID | None = None,
    saved_query_id: uuid.UUID | None = None,
) -> QueryContext:
    """The user's access to the database as it is now. 404 for an unknown database, 403 without access, 409 if off."""
    try:
        async with app_state.session_factory() as session:
            ctx = await query_context_for(
                session,
                user.id,
                user.role,
                connection_id,
                conversation_id=conversation_id,
                saved_query_id=saved_query_id,
            )
    except NoAccess:
        raise HTTPException(403, NO_ACCESS) from None
    except UnknownConnection:
        raise HTTPException(404, UNKNOWN_CONNECTION) from None
    if ctx.connection.status == "disabled":
        raise HTTPException(409, TURNED_OFF)
    return ctx


async def approve_and_start(
    app_state, ctx: QueryContext, sql: str, on_done: Callable[[RunOutcome], Awaitable[None]] | None = None
) -> uuid.UUID:
    """Store the user's go-ahead for this SQL and start it. 422 if the SQL doesn't pass the checks."""
    try:
        await app_state.query_service.record_approval(ctx, sql, approved_by=ctx.user_id)
    except (QueryRejected, QueryFailed) as e:
        raise HTTPException(422, str(e)) from None
    return await start_approved_run(app_state, ctx, sql, on_done)


async def start_approved_run(
    app_state, ctx: QueryContext, sql: str, on_done: Callable[[RunOutcome], Awaitable[None]] | None = None
) -> uuid.UUID:
    """Run the SQL in the background, then on_done. Returns the run's id at once, for polling."""
    run_id = uuid.uuid4()
    app_state.pending_runs[run_id] = ctx.user_id

    async def run() -> None:
        try:
            outcome = await app_state.query_service.run(ctx, sql, run_id=run_id)
            if on_done is not None:
                await on_done(outcome)
        finally:
            del app_state.pending_runs[run_id]

    task = asyncio.create_task(run())
    app_state.turns.add(task)
    task.add_done_callback(app_state.turns.discard)
    return run_id

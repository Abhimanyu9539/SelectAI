"""Admins run SQL they edited, on an answer or on its own. And anyone polls their own run in the background."""

import uuid
from functools import partial
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, model_validator

from selectai.agent.store import ConversationStore
from selectai.api.deps import CurrentUser, SignedIn, require_admin
from selectai.api.routes.conversations import answered_turn
from selectai.api.runs import RunView, approve_and_start, direct_run_context, run_view, stored_run_view
from selectai.appdb.models import QueryRun
from selectai.query.service import QueryContext, RunOutcome

router = APIRouter(tags=["queries"])

Admin = Annotated[CurrentUser, Depends(require_admin)]
NO_RUN = "Query run not found."
ONE_DATABASE = "A conversation stays on one database."


class DirectRunIn(BaseModel):
    """SQL to run. With a conversation and turn, its result replaces that answer's."""

    connection_id: str
    sql: str
    conversation_id: uuid.UUID | None = None
    turn: int | None = None

    @model_validator(mode="after")
    def _both_or_neither(self) -> "DirectRunIn":
        if (self.conversation_id is None) != (self.turn is None):
            raise ValueError("Give both a conversation and a turn, or neither.")
        return self


@router.post("/queries/run")
async def run(body: DirectRunIn, request: Request, user: Admin) -> RunView:
    """Run it now. It goes through the same checks as any query."""
    state = request.app.state
    ctx = await _context(state, user, body)
    outcome = await state.query_service.run(ctx, body.sql, always_ask=True)
    await _show_on_answer(state.store, body, outcome)
    return run_view(outcome)


@router.post("/queries/approve", status_code=202)
async def approve(body: DirectRunIn, request: Request, user: Admin) -> dict:
    """Run it over the scan limit, in the background. The page polls GET /query-runs/{run_id}."""
    state = request.app.state
    ctx = await _context(state, user, body)
    return {"run_id": await approve_and_start(state, ctx, body.sql, partial(_show_on_answer, state.store, body))}


@router.get("/query-runs/{run_id}")
async def get_run(run_id: uuid.UUID, request: Request, user: SignedIn) -> RunView:
    """How the user's run is doing. 404 also for another user's run, so its existence isn't revealed."""
    state = request.app.state
    # Pending first: the row can already say ok while the run's last step (on_done) is still being saved.
    if state.pending_runs.get(run_id) == user.id:
        return RunView(status="running")
    async with state.session_factory() as session:
        run = await session.get(QueryRun, run_id)
    if run is None or run.user_id != user.id:
        raise HTTPException(404, NO_RUN)
    return stored_run_view(run)


async def _context(state, user: CurrentUser, body: DirectRunIn) -> QueryContext:
    if body.conversation_id is not None:
        row, _ = await answered_turn(state, user, body.conversation_id, body.turn)
        if row.connection_id != body.connection_id:
            raise HTTPException(422, ONE_DATABASE)
    return await direct_run_context(state, user, body.connection_id, conversation_id=body.conversation_id)


async def _show_on_answer(store: ConversationStore, body: DirectRunIn, outcome: RunOutcome) -> None:
    """Put the new result on the edited answer. A run without a result changes nothing."""
    if body.conversation_id is not None and outcome.status == "ok":
        columns = [c.name for c in outcome.result.columns]
        await store.save_sql_edit(body.conversation_id, body.turn, outcome.result.result_id, body.sql, columns)

"""Saved queries: keep an answer's question, query and chart, and run it again. Only their owner can use them.

Another user's saved query gives 404, so its existence isn't revealed. Staff never get the SQL of their own.
"""

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from selectai.agent.specs import ChartSpec
from selectai.api.deps import CurrentUser, SignedIn, get_session
from selectai.api.redact import redact_for
from selectai.api.routes.conversations import Question
from selectai.api.runs import RunView, approve_and_start, direct_run_context, run_view
from selectai.api.saving import saved_query_from_turn
from selectai.appdb.models import SavedQuery
from selectai.appdb.saved_queries import (
    delete_saved_query,
    get_saved_query,
    list_saved_queries,
    update_saved_query,
)
from selectai.connections.registry import get_connection
from selectai.query.parse import QueryRejected, validate_select

router = APIRouter(prefix="/saved-queries", tags=["saved queries"])

Session = Annotated[AsyncSession, Depends(get_session)]
NOT_FOUND = "Saved query not found."
SQL_ADMINS_ONLY = "Only admins can edit SQL."
ON_A_DASHBOARD = "This query is on a dashboard. Remove the report first."


class SaveTurn(BaseModel):
    conversation_id: uuid.UUID
    turn: int


class SavedQueryChange(BaseModel):
    """Only the fields sent are changed, so the defaults are never used. A null chart_spec removes the chart."""

    question: Question = ""
    chart_spec: ChartSpec | None = None
    sql: str = ""


class SavedQueryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    connection_id: str
    question: str
    sql: str
    chart_spec: ChartSpec | None
    created_at: datetime
    updated_at: datetime


@router.post("", status_code=201)
async def save_answer(body: SaveTurn, request: Request, user: SignedIn, session: Session) -> dict:
    """Save what the turn shows now (see saved_query_from_turn)."""
    store = request.app.state.store
    return _out(user, await saved_query_from_turn(session, store, user, body.conversation_id, body.turn))


@router.get("")
async def list_own(user: SignedIn, session: Session, connection_id: str | None = None) -> list[dict]:
    return [_out(user, saved) for saved in await list_saved_queries(session, user.id, connection_id)]


@router.get("/{saved_query_id}")
async def get_one(saved_query_id: uuid.UUID, user: SignedIn, session: Session) -> dict:
    return _out(user, await _owned(session, user, saved_query_id))


@router.patch("/{saved_query_id}")
async def change(saved_query_id: uuid.UUID, body: SavedQueryChange, user: SignedIn, session: Session) -> dict:
    saved = await _owned(session, user, saved_query_id)
    changes = body.model_dump(mode="json", exclude_unset=True)
    if "sql" in changes:
        if user.role != "admin":
            raise HTTPException(403, SQL_ADMINS_ONLY)
        connection = await get_connection(session, saved.connection_id)
        try:
            validate_select(body.sql, connection.dialect)
        except QueryRejected as e:
            raise HTTPException(422, e.message) from None
    return _out(user, await update_saved_query(session, saved.id, **changes))


@router.delete("/{saved_query_id}", status_code=204)
async def delete(saved_query_id: uuid.UUID, user: SignedIn, session: Session) -> None:
    saved = await _owned(session, user, saved_query_id)
    try:
        await delete_saved_query(session, saved.id)
    except IntegrityError:  # reports is the only table that holds on to a saved query
        raise HTTPException(409, ON_A_DASHBOARD) from None


@router.post("/{saved_query_id}/run")
async def run(saved_query_id: uuid.UUID, request: Request, user: SignedIn, session: Session) -> RunView:
    """Run it now. The SQL and the user's access are checked again, as for any query."""
    state = request.app.state
    saved = await _owned(session, user, saved_query_id)
    ctx = await direct_run_context(state, user, saved.connection_id, saved_query_id=saved.id)
    return run_view(await state.query_service.run(ctx, saved.sql, always_ask=True))


@router.post("/{saved_query_id}/approve", status_code=202)
async def approve(saved_query_id: uuid.UUID, request: Request, user: SignedIn, session: Session) -> dict:
    """Run it over the scan limit, in the background. The page polls GET /query-runs/{run_id}."""
    state = request.app.state
    saved = await _owned(session, user, saved_query_id)
    ctx = await direct_run_context(state, user, saved.connection_id, saved_query_id=saved.id)
    return {"run_id": await approve_and_start(state, ctx, saved.sql)}


async def _owned(session: AsyncSession, user: CurrentUser, id: uuid.UUID) -> SavedQuery:
    saved = await get_saved_query(session, id)
    if saved is None or saved.owner_id != user.id:
        raise HTTPException(404, NOT_FOUND)
    return saved


def _out(user: CurrentUser, saved: SavedQuery) -> dict[str, Any]:
    return redact_for(user.role, SavedQueryOut.model_validate(saved).model_dump(mode="json"))

"""Conversations: ask, follow up, reply to a pause, change an answer's chart, undo an SQL edit, and list, read, share
or delete them.

Every endpoint checks ownership. Another user's conversation gives 404, so its existence isn't revealed.
The quick part of a turn runs before the reply, and the rest runs in the background (see _in_background).
"""

import asyncio
import secrets
import uuid
from collections.abc import Coroutine
from dataclasses import replace
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, StringConstraints

from selectai.agent.loop import ResumeInvalid, ResumeReply
from selectai.agent.specs import ChartSpec, chart_problems
from selectai.agent.store import ConversationBusy, ConversationRow
from selectai.agent.tools import ToolContext
from selectai.api.deps import (
    CurrentUser,
    SignedIn,
    build_tool_context,
    owned_conversation,
    today_for,
)
from selectai.api.redact import redact_for
from selectai.api.views import conversation_detail, conversation_summary, current_result_id
from selectai.appdb.feedback import ratings_for
from selectai.connections.registry import NoAccess, UnknownConnection

router = APIRouter(prefix="/conversations", tags=["conversations"])

UNKNOWN_CONNECTION = "That database isn't available."
NO_ACCESS = "You don't have access to this database."
TURNED_OFF = "This database is turned off."
BUSY = "Select AI is still working on this conversation."
NOT_WAITING = "This conversation isn't waiting for a reply."
NO_ANSWER = "Answer not found."

Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class NewConversation(BaseModel):
    question: Question
    connection_id: str


class FollowUp(BaseModel):
    question: Question


@router.post("", status_code=201)
async def create_conversation(body: NewConversation, request: Request, user: SignedIn) -> dict:
    return {"id": await start_conversation(request.app.state, user, body.connection_id, body.question)}


@router.post("/{conversation_id}/messages", status_code=202)
async def follow_up(conversation_id: uuid.UUID, body: FollowUp, request: Request, user: SignedIn) -> dict:
    state = request.app.state
    row = await owned_conversation(state, user, conversation_id)
    tctx = await _tool_context(state, user, row.connection_id, row.id)
    try:
        await state.agent.start_turn(row.id, body.question, tctx, today_for(state.settings), first=False)
    except ConversationBusy:
        raise HTTPException(409, BUSY) from None
    _in_background(state, state.agent.run_turn(row.id, tctx))
    return {"id": row.id}


@router.post("/{conversation_id}/resume", status_code=202)
async def resume(conversation_id: uuid.UUID, reply: ResumeReply, request: Request, user: SignedIn) -> dict:
    state = request.app.state
    row = await owned_conversation(state, user, conversation_id)
    tctx = await _tool_context(state, user, row.connection_id, row.id)
    try:
        prepared = await state.agent.prepare_resume(row.id, reply, tctx)
    except ConversationBusy:
        raise HTTPException(409, NOT_WAITING) from None
    except ResumeInvalid as e:
        raise HTTPException(422, str(e)) from None
    _in_background(state, state.agent.finish_resume(prepared, tctx))
    return {"id": row.id}


@router.get("")
async def list_conversations(
    request: Request,
    user: SignedIn,
    q: str | None = None,
    connection_id: str | None = None,
    type: Literal["charts", "tables", "pinned"] | None = None,
) -> list[dict]:
    rows = await request.app.state.store.list_for_user(user.id, q, connection_id, type)
    return [redact_for(user.role, conversation_summary(row)) for row in rows]


@router.get("/{conversation_id}")
async def get_conversation(conversation_id: uuid.UUID, request: Request, user: SignedIn) -> dict:
    state = request.app.state
    row = await owned_conversation(state, user, conversation_id)
    events = await state.store.events_after(row.id, 0)
    async with state.session_factory() as session:
        ratings = await ratings_for(session, row.id, user.id)
    return redact_for(user.role, conversation_detail(row, events, ratings))


@router.delete("/{conversation_id}", status_code=204)
async def delete_conversation(conversation_id: uuid.UUID, request: Request, user: SignedIn) -> None:
    state = request.app.state
    row = await owned_conversation(state, user, conversation_id)
    await state.store.delete(row.id)


@router.post("/{conversation_id}/share")
async def share(conversation_id: uuid.UUID, request: Request, user: SignedIn) -> dict[str, str]:
    """Turn the share link on, or give the one that is on already. Signed-in users open it with GET /shared/{token}."""
    state = request.app.state
    row = await owned_conversation(state, user, conversation_id)
    if row.share_token is None:
        await state.store.set_share_token(row.id, secrets.token_urlsafe(16))
        # Read back: with two clicks at once, the first one's token stays.
        row = await owned_conversation(state, user, conversation_id)
    return {"token": row.share_token, "path": f"/s/{row.share_token}"}


@router.delete("/{conversation_id}/share", status_code=204)
async def stop_sharing(conversation_id: uuid.UUID, request: Request, user: SignedIn) -> None:
    state = request.app.state
    row = await owned_conversation(state, user, conversation_id)
    await state.store.set_share_token(row.id, None)


@router.put("/{conversation_id}/turns/{turn}/chart")
async def save_chart(
    conversation_id: uuid.UUID, turn: int, chart: ChartSpec, request: Request, user: SignedIn
) -> dict[str, ChartSpec]:
    store = request.app.state.store
    row, turn_answer = await answered_turn(request.app.state, user, conversation_id, turn)
    results = await store.results_for(row.id)
    problems = chart_problems(chart, results.get(current_result_id(row, turn, turn_answer), []))
    if problems:
        raise HTTPException(422, " ".join(problems))
    await store.set_override(row.id, turn, "chart", chart.model_dump(mode="json"))
    return {"chart": chart}


@router.delete("/{conversation_id}/turns/{turn}/chart", status_code=204)
async def reset_chart(conversation_id: uuid.UUID, turn: int, request: Request, user: SignedIn) -> None:
    """Reset to Select AI's pick."""
    row, _ = await answered_turn(request.app.state, user, conversation_id, turn)
    await request.app.state.store.clear_override(row.id, turn, ["chart"])


@router.delete("/{conversation_id}/turns/{turn}/result", status_code=204)
async def reset_result(conversation_id: uuid.UUID, turn: int, request: Request, user: SignedIn) -> None:
    """Back to Select AI's SQL: its result and its chart, without the edits (see POST /queries/run)."""
    row, _ = await answered_turn(request.app.state, user, conversation_id, turn)
    await request.app.state.store.clear_override(row.id, turn, ["result_id", "sql", "sql_edited", "chart"])


async def start_conversation(app_state, user: CurrentUser, connection_id: str, question: str) -> uuid.UUID:
    """A new conversation of the user's, with its first turn running in the background.

    404 for an unknown database, 403 without access to it, and 409 if it is turned off.
    """
    # Built before the conversation exists, so an unknown connection leaves nothing behind.
    tctx = await _tool_context(app_state, user, connection_id, None)
    if tctx.query.connection.status == "disabled":
        raise HTTPException(409, TURNED_OFF)
    cid = await app_state.store.create(user.id, connection_id, question)
    tctx = ToolContext(replace(tctx.query, conversation_id=cid), tctx.service)
    await app_state.agent.start_turn(cid, question, tctx, today_for(app_state.settings), first=True)
    _in_background(app_state, app_state.agent.run_turn(cid, tctx))
    return cid


async def answered_turn(
    state, user: CurrentUser, conversation_id: uuid.UUID, turn: int
) -> tuple[ConversationRow, dict[str, Any]]:
    """The user's conversation and the turn's answer.completed payload. 404 if either is missing."""
    row = await owned_conversation(state, user, conversation_id)
    turn_answer = await state.store.turn_answer(row.id, turn)
    if turn_answer is None:
        raise HTTPException(404, NO_ANSWER)
    return row, turn_answer


async def _tool_context(state, user: CurrentUser, connection_id: str, conversation_id: uuid.UUID | None) -> ToolContext:
    try:
        return await build_tool_context(state, user, connection_id, conversation_id)
    except NoAccess:
        raise HTTPException(403, NO_ACCESS) from None
    except UnknownConnection:
        raise HTTPException(404, UNKNOWN_CONNECTION) from None


def _in_background(state, work: Coroutine[Any, Any, Any]) -> None:
    """Run the long part of a turn after the reply. state.turns holds the task until it ends."""
    task = asyncio.create_task(work)
    state.turns.add(task)
    task.add_done_callback(state.turns.discard)

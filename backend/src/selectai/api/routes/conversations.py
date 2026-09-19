"""Conversations: ask, follow up, reply to a pause, and list, read or delete them.

Every endpoint checks ownership. Another user's conversation gives 404, so its existence isn't revealed.
The quick part of a turn runs before the reply, and the rest runs in the background (see _in_background).
"""

import asyncio
import uuid
from collections.abc import Coroutine
from dataclasses import replace
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, StringConstraints

from selectai.agent.loop import ResumeInvalid, ResumeReply
from selectai.agent.store import ConversationBusy, ConversationRow
from selectai.agent.tools import ToolContext
from selectai.api.deps import (
    CurrentUser,
    build_tool_context,
    get_current_user,
    today_for,
)
from selectai.api.redact import redact_for
from selectai.api.views import conversation_detail, conversation_summary
from selectai.connections.registry import UnknownConnection

router = APIRouter(prefix="/conversations", tags=["conversations"])

NOT_FOUND = "Conversation not found."
UNKNOWN_CONNECTION = "That database isn't available."
BUSY = "Select AI is still working on this conversation."
NOT_WAITING = "This conversation isn't waiting for a reply."

Question = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
]
SignedIn = Annotated[CurrentUser, Depends(get_current_user)]


class NewConversation(BaseModel):
    question: Question
    connection_id: str


class FollowUp(BaseModel):
    question: Question


@router.post("", status_code=201)
async def create_conversation(
    body: NewConversation, request: Request, user: SignedIn
) -> dict:
    state = request.app.state
    # Built before the conversation exists, so an unknown connection leaves nothing behind.
    tctx = await _tool_context(state, user, body.connection_id, None)
    cid = await state.store.create(user.id, body.connection_id, body.question)
    tctx = ToolContext(replace(tctx.query, conversation_id=cid), tctx.service)
    await state.agent.start_turn(
        cid, body.question, tctx, today_for(state.settings), first=True
    )
    _in_background(state, state.agent.run_turn(cid, tctx))
    return {"id": cid}


@router.post("/{conversation_id}/messages", status_code=202)
async def follow_up(
    conversation_id: uuid.UUID, body: FollowUp, request: Request, user: SignedIn
) -> dict:
    state = request.app.state
    row = await _own(state, user, conversation_id)
    tctx = await _tool_context(state, user, row.connection_id, row.id)
    try:
        await state.agent.start_turn(
            row.id, body.question, tctx, today_for(state.settings), first=False
        )
    except ConversationBusy:
        raise HTTPException(409, BUSY) from None
    _in_background(state, state.agent.run_turn(row.id, tctx))
    return {"id": row.id}


@router.post("/{conversation_id}/resume", status_code=202)
async def resume(
    conversation_id: uuid.UUID, reply: ResumeReply, request: Request, user: SignedIn
) -> dict:
    state = request.app.state
    row = await _own(state, user, conversation_id)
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
) -> list[dict]:
    rows = await request.app.state.store.list_for_user(user.id, q, connection_id)
    return [conversation_summary(row) for row in rows]


@router.get("/{conversation_id}")
async def get_conversation(
    conversation_id: uuid.UUID, request: Request, user: SignedIn
) -> dict:
    state = request.app.state
    row = await _own(state, user, conversation_id)
    events = await state.store.events_after(row.id, 0)
    return redact_for(user.role, conversation_detail(row, events))


@router.delete("/{conversation_id}", status_code=204)
async def delete_conversation(
    conversation_id: uuid.UUID, request: Request, user: SignedIn
) -> None:
    state = request.app.state
    row = await _own(state, user, conversation_id)
    await state.store.delete(row.id)


async def _own(state, user: CurrentUser, conversation_id: uuid.UUID) -> ConversationRow:
    row = await state.store.get(conversation_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(404, NOT_FOUND)
    return row


async def _tool_context(
    state, user: CurrentUser, connection_id: str, conversation_id: uuid.UUID | None
) -> ToolContext:
    try:
        return await build_tool_context(state, user, connection_id, conversation_id)
    except UnknownConnection:
        raise HTTPException(404, UNKNOWN_CONNECTION) from None


def _in_background(state, work: Coroutine[Any, Any, Any]) -> None:
    """Run the long part of a turn after the reply. state.turns holds the task until it ends."""
    task = asyncio.create_task(work)
    state.turns.add(task)
    task.add_done_callback(state.turns.discard)

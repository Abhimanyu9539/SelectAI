"""Feedback: users rate their own answers, and admins review the ratings with the conversation's full trace.

The trace holds SQL and isn't redacted, because only admins can read it.
"""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, StringConstraints
from sqlalchemy.ext.asyncio import AsyncSession

from selectai.api.deps import CurrentUser, SignedIn, get_session, owned_conversation, require_admin
from selectai.appdb.feedback import (
    feedback_detail,
    get_feedback,
    list_feedback,
    resolve_feedback,
    upsert_feedback,
)

router = APIRouter(prefix="/feedback", tags=["feedback"])

Session = Annotated[AsyncSession, Depends(get_session)]
Admin = Annotated[CurrentUser, Depends(require_admin)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]
Rating = Literal["up", "down"]
NOT_FOUND = "Feedback not found."
NOTHING_TO_RATE = "There's no answer to rate yet."


class FeedbackIn(BaseModel):
    conversation_id: uuid.UUID
    turn: int
    rating: Rating
    comment: Note | None = None


class Resolve(BaseModel):
    resolution: Note


@router.post("")
async def rate(body: FeedbackIn, request: Request, user: SignedIn, session: Session) -> dict:
    """Rate an answer, or change its rating. What is sent replaces the earlier rating and comment."""
    state = request.app.state
    row = await owned_conversation(state, user, body.conversation_id)
    if await state.store.turn_answer(row.id, body.turn) is None:
        raise HTTPException(422, NOTHING_TO_RATE)
    feedback = await upsert_feedback(session, row.id, body.turn, user.id, body.rating, body.comment or None)
    return {"id": feedback.id, "rating": feedback.rating}


@router.get("")
async def review_queue(
    admin: Admin,
    session: Session,
    rating: Rating | None = None,
    status: Literal["open", "resolved"] | None = None,
    connection_id: str | None = None,
) -> list[dict]:
    return await list_feedback(session, rating, status, connection_id)


@router.get("/{feedback_id}")
async def review(feedback_id: uuid.UUID, request: Request, admin: Admin, session: Session) -> dict:
    feedback = await get_feedback(session, feedback_id)
    if feedback is None:
        raise HTTPException(404, NOT_FOUND)
    answer = await request.app.state.store.turn_answer(feedback.conversation_id, feedback.turn)
    return {**await feedback_detail(session, feedback), "answer": answer}


@router.post("/{feedback_id}/resolve")
async def resolve(feedback_id: uuid.UUID, body: Resolve, admin: Admin, session: Session) -> dict:
    try:
        await resolve_feedback(session, feedback_id, admin.id, body.resolution)
    except LookupError as e:
        raise HTTPException(404, NOT_FOUND) from e
    return {"id": feedback_id, "status": "resolved"}

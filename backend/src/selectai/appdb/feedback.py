"""Feedback: one user's thumbs up or down on one turn's answer, and the admins' review queue built from it."""

import uuid
from typing import Any

from sqlalchemy import ColumnElement, and_, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from selectai.appdb.models import AgentStep, Conversation, Feedback, Message, QueryRun, User


async def upsert_feedback(
    session: AsyncSession, conversation_id: uuid.UUID, turn: int, user_id: uuid.UUID, rating: str, comment: str | None
) -> Feedback:
    """Save the user's feedback on a turn. A change replaces the rating and comment, and opens it for review again."""
    mine = {"conversation_id": conversation_id, "turn": turn, "user_id": user_id}
    await session.execute(
        insert(Feedback)
        .values(**mine, rating=rating, comment=comment)
        .on_conflict_do_update(
            index_elements=list(mine),
            set_={"rating": rating, "comment": comment, "status": "open", "resolved_by": None, "resolution": None},
            where=or_(Feedback.rating != rating, Feedback.comment.is_distinct_from(comment)),
        )
    )
    await session.commit()
    return await session.scalar(select(Feedback).filter_by(**mine))


async def ratings_for(session: AsyncSession, conversation_id: uuid.UUID, user_id: uuid.UUID) -> dict[str, str]:
    """The user's ratings in a conversation: {"<turn>": "up" or "down"}."""
    rows = await session.execute(
        select(Feedback.turn, Feedback.rating)
        .where(Feedback.conversation_id == conversation_id, Feedback.user_id == user_id)
        .order_by(Feedback.turn)
    )
    return {str(turn): rating for turn, rating in rows}


async def list_feedback(
    session: AsyncSession, rating: str | None = None, status: str | None = None, connection_id: str | None = None
) -> list[dict[str, Any]]:
    """The review queue, newest first, each with who gave it and the turn's question."""
    filters = []
    if rating is not None:
        filters.append(Feedback.rating == rating)
    if status is not None:
        filters.append(Feedback.status == status)
    if connection_id is not None:
        filters.append(Conversation.connection_id == connection_id)
    return await _queue(session, *filters)


async def get_feedback(session: AsyncSession, id: uuid.UUID) -> Feedback | None:
    return await session.get(Feedback, id)


async def feedback_detail(session: AsyncSession, feedback: Feedback) -> dict[str, Any]:
    """One row of the queue, with its conversation's trace and, once it is resolved, by whom and their note.

    Holds SQL, so only admins may read it.
    """
    [row] = await _queue(session, Feedback.id == feedback.id)
    detail = {**row, "trace": await _trace(session, feedback.conversation_id)}
    if feedback.status == "resolved":
        name = await session.scalar(select(User.name).where(User.id == feedback.resolved_by))
        detail["resolved"] = {"by": name, "note": feedback.resolution}
    return detail


async def resolve_feedback(session: AsyncSession, id: uuid.UUID, resolved_by: uuid.UUID, resolution: str) -> None:
    """Mark it reviewed, with the admin's note. Raises LookupError for an unknown id."""
    result = await session.execute(
        update(Feedback)
        .where(Feedback.id == id)
        .values(status="resolved", resolved_by=resolved_by, resolution=resolution)
    )
    if result.rowcount == 0:
        raise LookupError(f"no feedback with id {id}")
    await session.commit()


async def _queue(session: AsyncSession, *filters: ColumnElement[bool]) -> list[dict[str, Any]]:
    rows = await session.execute(
        select(
            Feedback.id,
            Feedback.conversation_id,
            Feedback.turn,
            Feedback.rating,
            Feedback.comment,
            Feedback.status,
            User.name.label("user_name"),
            Conversation.connection_id,
            AgentStep.payload["question"].astext.label("question"),
            Feedback.created_at,
        )
        .join(User, User.id == Feedback.user_id)
        .join(Conversation, Conversation.id == Feedback.conversation_id)
        # Every turn starts with exactly one turn.started event, which holds its question.
        .join(
            AgentStep,
            and_(
                AgentStep.conversation_id == Feedback.conversation_id,
                AgentStep.turn == Feedback.turn,
                AgentStep.event_type == "turn.started",
            ),
        )
        .where(*filters)
        .order_by(Feedback.created_at.desc())
    )
    return [dict(row) for row in rows.mappings()]


async def _trace(session: AsyncSession, conversation_id: uuid.UUID) -> dict[str, list[dict[str, Any]]]:
    """Everything stored about a conversation: its events, the messages sent to Claude and back, and its queries."""
    events = await session.execute(
        select(AgentStep.seq, AgentStep.turn, AgentStep.event_type.label("type"), AgentStep.payload)
        .where(AgentStep.conversation_id == conversation_id)
        .order_by(AgentStep.seq)
    )
    messages = await session.execute(
        select(Message.position, Message.role, Message.content)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.position)
    )
    runs = await session.execute(
        select(
            QueryRun.id,
            QueryRun.created_at,
            QueryRun.status,
            QueryRun.sql,
            QueryRun.final_sql,
            QueryRun.tables,
            QueryRun.rows_scanned_estimate,
            QueryRun.rows_returned,
            QueryRun.duration_s,
            QueryRun.error,
        )
        .where(QueryRun.conversation_id == conversation_id)
        .order_by(QueryRun.created_at)
    )
    return {
        "events": [dict(row) for row in events.mappings()],
        "messages": [dict(row) for row in messages.mappings()],
        "runs": [dict(row) for row in runs.mappings()],
    }

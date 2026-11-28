"""Saved queries: a question, its SQL and its chart, kept by one user to run again."""

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from selectai.appdb.models import SavedQuery


async def create_saved_query(
    session: AsyncSession,
    owner_id: uuid.UUID,
    connection_id: str,
    question: str,
    sql: str,
    chart_spec: dict[str, Any] | None,
    *,
    source_conversation_id: uuid.UUID | None = None,
    source_turn: int | None = None,
) -> SavedQuery:
    saved = SavedQuery(
        owner_id=owner_id,
        connection_id=connection_id,
        question=question,
        sql=sql,
        chart_spec=chart_spec,
        source_conversation_id=source_conversation_id,
        source_turn=source_turn,
    )
    session.add(saved)
    await session.commit()
    await session.refresh(saved)  # loads the server defaults: created_at and updated_at
    return saved


async def list_saved_queries(
    session: AsyncSession, owner_id: uuid.UUID, connection_id: str | None = None
) -> list[SavedQuery]:
    """The owner's saved queries, the last changed first."""
    query = select(SavedQuery).where(SavedQuery.owner_id == owner_id)
    if connection_id is not None:
        query = query.where(SavedQuery.connection_id == connection_id)
    return list(await session.scalars(query.order_by(SavedQuery.updated_at.desc())))


async def get_saved_query(session: AsyncSession, id: uuid.UUID) -> SavedQuery | None:
    return await session.get(SavedQuery, id)


async def update_saved_query(session: AsyncSession, id: uuid.UUID, **fields: Any) -> SavedQuery:
    """Change the fields given and commit. Raises LookupError for an unknown id."""
    saved = await session.get(SavedQuery, id)
    if saved is None:
        raise LookupError(f"no saved query with id {id}")
    for name, value in fields.items():
        setattr(saved, name, value)
    saved.updated_at = func.now()
    await session.commit()
    await session.refresh(saved)  # reads the new updated_at
    return saved


async def delete_saved_query(session: AsyncSession, id: uuid.UUID) -> None:
    saved = await session.get(SavedQuery, id)
    if saved is not None:
        await session.delete(saved)
        await session.commit()

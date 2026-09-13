"""Deletes conversations and query runs past the retention window. Approvals stay: they record who approved what."""

from datetime import datetime, timedelta

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from selectai.appdb.models import Conversation, QueryRun


async def purge_expired(session: AsyncSession, now: datetime, retention_days: int) -> dict[str, int]:
    """Delete what is older than now - retention_days and commit. Returns how many rows of each went."""
    cutoff = now - timedelta(days=retention_days)
    # Messages and agent steps go with their conversation (ON DELETE CASCADE).
    conversations = await session.execute(delete(Conversation).where(Conversation.updated_at < cutoff))
    query_runs = await session.execute(delete(QueryRun).where(QueryRun.created_at < cutoff))
    await session.commit()
    return {"conversations": conversations.rowcount, "query_runs": query_runs.rowcount}

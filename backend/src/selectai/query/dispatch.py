"""Where approved over-limit queries run. InlineDispatcher runs them in this process; Task 23 adds Celery."""

import asyncio
from typing import Protocol

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from selectai.config import Settings
from selectai.connections.registry import get_target_url
from selectai.query.results import QueryResult, build_result
from selectai.query.runner import run_select


class ApprovedQueryDispatcher(Protocol):
    async def run_approved(self, connection_id: str, final_sql: str) -> QueryResult:
        """Raises QueryTimeout or QueryFailed."""
        ...


async def run_query(session_factory: async_sessionmaker[AsyncSession], settings: Settings,
                    connection_id: str, final_sql: str, timeout_s: int) -> QueryResult:
    """Run capped SQL on a connection in a thread. Raises QueryTimeout or QueryFailed."""
    async with session_factory() as session:
        url = await get_target_url(session, connection_id, settings.fernet_key.get_secret_value())
    raw = await asyncio.to_thread(run_select, url, final_sql, timeout_s, settings.row_cap)
    return build_result(raw.columns, raw.rows, raw.truncated, raw.duration_s)


class InlineDispatcher:
    """Runs approved queries in this process, with the approved-query timeout. Used by tests and evals."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession], settings: Settings):
        self.session_factory = session_factory
        self.settings = settings

    async def run_approved(self, connection_id: str, final_sql: str) -> QueryResult:
        return await run_query(self.session_factory, self.settings, connection_id, final_sql,
                               self.settings.approved_timeout_s)

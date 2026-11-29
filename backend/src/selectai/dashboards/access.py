"""Which tables a dashboard reads, and whether a user may see them all."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from selectai.appdb.models import Connection, Dashboard, QueryRun, Report, SavedQuery
from selectai.connections.registry import NoAccess, get_policy
from selectai.query.access import can_see_tables
from selectai.query.parse import QueryRejected, validate_select


def report_tables(sql: str, dialect: str) -> set[str]:
    """Raises QueryRejected for SQL that isn't one valid SELECT."""
    return set(validate_select(sql, dialect).tables)


async def dashboard_tables(session: AsyncSession, dashboard_id: uuid.UUID) -> set[str]:
    """Every table its reports read: in their saved SQL, and in the run whose result each one shows.

    The two differ after the SQL is edited, until the next refresh. Raises QueryRejected like report_tables.
    """
    rows = await session.execute(
        select(SavedQuery.sql, Connection.dialect, QueryRun.tables)
        .join(Report, Report.saved_query_id == SavedQuery.id)
        .join(Connection, Connection.id == SavedQuery.connection_id)
        .outerjoin(QueryRun, QueryRun.id == Report.last_run_id)
        .where(Report.dashboard_id == dashboard_id)
    )
    tables: set[str] = set()
    for sql, dialect, last_run_tables in rows:
        tables |= report_tables(sql, dialect) | set(last_run_tables or [])
    return tables


async def can_see_data(session: AsyncSession, user_id: uuid.UUID, role: str, dashboard: Dashboard) -> bool:
    """Whether the user's access, as it is now, covers every table the dashboard reads. True for one without reports.

    False when a report's tables can't be worked out. This says nothing about the share list.
    """
    try:
        policy = await get_policy(session, user_id, role, dashboard.connection_id)
        tables = await dashboard_tables(session, dashboard.id)
    except (NoAccess, QueryRejected):
        return False
    return can_see_tables(policy, tables)


async def first_hidden_table(
    session: AsyncSession, user_id: uuid.UUID, role: str, connection_id: str, tables: set[str]
) -> str | None:
    """The first of these tables, by name, that the user may not see. None if they may see them all."""
    try:
        policy = await get_policy(session, user_id, role, connection_id)
    except NoAccess:
        return min(tables, default=None)
    return min((t for t in tables if not can_see_tables(policy, {t})), default=None)

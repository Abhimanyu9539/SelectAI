"""What the dashboard and report routes share: who may view or change a dashboard, and the shapes they return.

A dashboard gives 404 to anyone but its owner and share list, so its existence isn't revealed.
"""

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from selectai.api.deps import CurrentUser
from selectai.appdb.models import Connection, Dashboard, Report, SavedQuery, User
from selectai.connections.registry import get_connection
from selectai.dashboards.access import can_see_data, first_hidden_table, report_tables
from selectai.dashboards.refresh import claim_for_refresh
from selectai.dashboards.store import (
    comment_counts,
    get_dashboard,
    get_report,
    list_reports,
    share_user_ids,
    shared_users,
)
from selectai.query.parse import QueryRejected

NOT_FOUND = "Dashboard not found."
NO_REPORT = "Report not found."
REFUSED = "You don't have access to the data on this dashboard."
OWNER_ONLY = "Only the dashboard owner can change it."
HIDDEN_DATA = "You don't have access to the data in this report."


async def find_dashboard(
    session: AsyncSession, user: CurrentUser, dashboard_id: uuid.UUID, not_found: str = NOT_FOUND
) -> Dashboard:
    """404 unless the user owns it or is on its share list. Before showing any data, use view_or_raise."""
    dashboard = await get_dashboard(session, dashboard_id)
    if dashboard is None or (
        dashboard.owner_id != user.id and user.id not in await share_user_ids(session, dashboard_id)
    ):
        raise HTTPException(404, not_found)
    return dashboard


async def view_or_raise(
    session: AsyncSession, user: CurrentUser, dashboard_id: uuid.UUID, not_found: str = NOT_FOUND
) -> Dashboard:
    """Like find_dashboard, and 403 unless the user, owner included, may see every table its reports use."""
    dashboard = await find_dashboard(session, user, dashboard_id, not_found)
    if not await can_see_data(session, user.id, user.role, dashboard):
        raise HTTPException(403, REFUSED)
    return dashboard


async def view_report_or_raise(
    session: AsyncSession, user: CurrentUser, report_id: uuid.UUID
) -> tuple[Report, Dashboard]:
    """The report and its dashboard, by view_or_raise's rule. A stranger gets the same 404 as for no report at all."""
    report = await get_report(session, report_id)
    if report is None:
        raise HTTPException(404, NO_REPORT)
    return report, await view_or_raise(session, user, report.dashboard_id, NO_REPORT)


def require_owner(user: CurrentUser, dashboard: Dashboard) -> None:
    if dashboard.owner_id != user.id:
        raise HTTPException(403, OWNER_ONLY)


async def require_fits(
    session: AsyncSession, owner: CurrentUser, dashboard: Dashboard, connection_id: str, sql: str
) -> None:
    """Whether this query may go on the dashboard. A report closes it to anyone who can't see the report's tables.

    422 for another database or SQL that doesn't pass the checks, 403 if the owner can't see one of the tables, and
    409 if someone on the share list can't.
    """
    connection = await get_connection(session, dashboard.connection_id)
    if connection_id != connection.id:
        raise HTTPException(422, f"This dashboard uses {connection.name}. Pin answers from the same database.")
    try:
        tables = report_tables(sql, connection.dialect)
    except QueryRejected as e:
        raise HTTPException(422, e.message) from None

    if await first_hidden_table(session, owner.id, owner.role, connection.id, tables):
        raise HTTPException(403, HIDDEN_DATA)
    for member in await shared_users(session, dashboard.id):
        table = await first_hidden_table(session, member.id, member.role, connection.id, tables)
        if table:
            message = f"{member.name} can't see {table}, so this report can't go on a dashboard shared with them."
            raise HTTPException(409, message)


async def start_refresh(app_state, session: AsyncSession, report_ids: list[uuid.UUID]) -> list[uuid.UUID]:
    """Queue a refresh of each report that isn't refreshing already. Returns the ids of those."""
    claimed = await claim_for_refresh(session, report_ids, datetime.now(UTC), app_state.settings.refresh_stale_after_s)
    await app_state.report_dispatcher.enqueue(claimed)
    return claimed


async def dashboard_summary(session: AsyncSession, user: CurrentUser, dashboard: Dashboard) -> dict[str, Any]:
    """One line of the dashboards list."""
    reports = await list_reports(session, dashboard.id)
    return {
        **await _heading(session, user, dashboard),
        "report_count": len(reports),
        "last_refreshed_at": _last_refreshed_at(reports),
        "schedule": dashboard.schedule,
    }


async def dashboard_view(session: AsyncSession, user: CurrentUser, dashboard: Dashboard) -> dict[str, Any]:
    """The dashboard with its reports, for the page. Not yet redacted."""
    reports = await list_reports(session, dashboard.id)
    comments = await comment_counts(session, dashboard.id)
    queries = await session.scalars(select(SavedQuery).where(SavedQuery.id.in_([r.saved_query_id for r in reports])))
    saved = {q.id: q for q in queries}
    return {
        **await _heading(session, user, dashboard),
        "can_approve": dashboard.owner_id == user.id or user.role == "admin",
        "schedule": dashboard.schedule,
        "next_refresh_at": dashboard.next_refresh_at,
        "insights_on": dashboard.insights_on,
        "last_refreshed_at": _last_refreshed_at(reports),
        "reports": [report_view(r, saved[r.saved_query_id], comments.get(r.id, 0)) for r in reports],
    }


def report_view(report: Report, saved: SavedQuery, comment_count: int) -> dict[str, Any]:
    """One report as the dashboard shows it. Not yet redacted."""
    return {
        "id": report.id,
        "name": report.name,
        "chart_spec": report.chart_spec,
        "saved_chart_spec": saved.chart_spec,
        "grid": report.grid,
        "refresh_mode": report.refresh_mode,
        "status": report.status,
        "status_detail": report.status_detail,
        "last_result_id": report.last_result_id,
        "last_refreshed_at": report.last_refreshed_at,
        "insight": report.insight,
        "source_question": saved.question,
        "comment_count": comment_count,
        "sql": saved.sql,
    }


async def _heading(session: AsyncSession, user: CurrentUser, dashboard: Dashboard) -> dict[str, Any]:
    """What the list and the view both start with."""
    connection = await session.get(Connection, dashboard.connection_id)
    owner = await session.get(User, dashboard.owner_id)
    return {
        "id": dashboard.id,
        "name": dashboard.name,
        "folder": dashboard.folder,
        "connection_id": dashboard.connection_id,
        "connection_name": connection.name,
        "owner_name": owner.name,
        "is_owner": dashboard.owner_id == user.id,
    }


def _last_refreshed_at(reports: list[Report]) -> datetime | None:
    return max((r.last_refreshed_at for r in reports if r.last_refreshed_at), default=None)

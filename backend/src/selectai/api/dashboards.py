"""What the dashboard and report routes share: who may view or change a dashboard, and the shapes they return.

A dashboard gives 404 to anyone but its owner and share list, so its existence isn't revealed.
"""

import uuid
from datetime import datetime
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from selectai.api.deps import CurrentUser
from selectai.appdb.models import Connection, Dashboard, Report, SavedQuery, User
from selectai.dashboards.access import can_see_data
from selectai.dashboards.store import comment_counts, get_dashboard, list_reports, share_user_ids

NOT_FOUND = "Dashboard not found."
REFUSED = "You don't have access to the data on this dashboard."
OWNER_ONLY = "Only the dashboard owner can change it."


async def find_dashboard(session: AsyncSession, user: CurrentUser, dashboard_id: uuid.UUID) -> Dashboard:
    """404 unless the user owns it or is on its share list. Before showing any data, use view_or_raise."""
    dashboard = await get_dashboard(session, dashboard_id)
    if dashboard is None or (
        dashboard.owner_id != user.id and user.id not in await share_user_ids(session, dashboard_id)
    ):
        raise HTTPException(404, NOT_FOUND)
    return dashboard


async def view_or_raise(session: AsyncSession, user: CurrentUser, dashboard_id: uuid.UUID) -> Dashboard:
    """Like find_dashboard, and 403 unless the user, owner included, may see every table its reports use."""
    dashboard = await find_dashboard(session, user, dashboard_id)
    if not await can_see_data(session, user.id, user.role, dashboard):
        raise HTTPException(403, REFUSED)
    return dashboard


def require_owner(user: CurrentUser, dashboard: Dashboard) -> None:
    if dashboard.owner_id != user.id:
        raise HTTPException(403, OWNER_ONLY)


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

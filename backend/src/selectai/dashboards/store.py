"""Dashboards in the app database: the dashboards themselves, their reports, share lists and comment counts."""

import uuid
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from selectai.appdb.models import Dashboard, DashboardShare, Report, ReportComment


async def create_dashboard(
    session: AsyncSession, owner_id: uuid.UUID, name: str, folder: str, connection_id: str
) -> Dashboard:
    dashboard = Dashboard(owner_id=owner_id, name=name, folder=folder, connection_id=connection_id)
    session.add(dashboard)
    await session.commit()
    await session.refresh(dashboard)  # loads the server defaults
    return dashboard


async def get_dashboard(session: AsyncSession, id: uuid.UUID) -> Dashboard | None:
    return await session.get(Dashboard, id)


async def list_dashboards_for(session: AsyncSession, user_id: uuid.UUID) -> list[Dashboard]:
    """The dashboards the user owns or is on the share list of, by folder and then name."""
    shared = select(DashboardShare.dashboard_id).where(DashboardShare.user_id == user_id)
    query = select(Dashboard).where(or_(Dashboard.owner_id == user_id, Dashboard.id.in_(shared)))
    return list(await session.scalars(query.order_by(Dashboard.folder, Dashboard.name)))


async def update_dashboard(session: AsyncSession, id: uuid.UUID, **fields: Any) -> Dashboard:
    """Change the fields given and commit. Raises LookupError for an unknown id."""
    dashboard = await session.get(Dashboard, id)
    if dashboard is None:
        raise LookupError(f"no dashboard with id {id}")
    for name, value in fields.items():
        setattr(dashboard, name, value)
    dashboard.updated_at = func.now()
    await session.commit()
    await session.refresh(dashboard)  # reads the new updated_at
    return dashboard


async def delete_dashboard(session: AsyncSession, id: uuid.UUID) -> None:
    """Delete it with its reports, comments and share list. The saved queries behind the reports stay."""
    dashboard = await session.get(Dashboard, id)
    if dashboard is not None:
        await session.delete(dashboard)
        await session.commit()


async def list_reports(session: AsyncSession, dashboard_id: uuid.UUID) -> list[Report]:
    """The dashboard's reports, the oldest first. Their grids say where each one goes."""
    query = select(Report).where(Report.dashboard_id == dashboard_id)
    return list(await session.scalars(query.order_by(Report.created_at)))


async def share_user_ids(session: AsyncSession, dashboard_id: uuid.UUID) -> list[uuid.UUID]:
    return list(
        await session.scalars(select(DashboardShare.user_id).where(DashboardShare.dashboard_id == dashboard_id))
    )


async def comment_counts(session: AsyncSession, dashboard_id: uuid.UUID) -> dict[uuid.UUID, int]:
    """Report id -> number of comments. A report without comments isn't in it."""
    rows = await session.execute(
        select(ReportComment.report_id, func.count())
        .join(Report, Report.id == ReportComment.report_id)
        .where(Report.dashboard_id == dashboard_id)
        .group_by(ReportComment.report_id)
    )
    return {report_id: count for report_id, count in rows}

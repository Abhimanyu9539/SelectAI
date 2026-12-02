"""Dashboards in the app database: the dashboards themselves, their reports, share lists and comments.

Also the grid: where a new report goes, and what fits.
"""

import uuid
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from selectai.agent.specs import ChartSpec
from selectai.appdb.models import Dashboard, DashboardShare, Report, ReportComment, User

GRID_COLUMNS = 12
MAX_HEIGHT = 20


@dataclass(frozen=True)
class GridItem:
    """A report's box, in grid cells from the top left."""

    x: int
    y: int
    w: int
    h: int


def default_size(chart: ChartSpec | None) -> tuple[int, int]:
    """The width and height a new report starts with."""
    return (3, 2) if chart is not None and chart.type == "kpi" else (6, 6)


def fits_grid(i: GridItem) -> bool:
    return i.x >= 0 and i.y >= 0 and i.w >= 1 and i.x + i.w <= GRID_COLUMNS and 1 <= i.h <= MAX_HEIGHT


def next_slot(items: list[GridItem], w: int, h: int, cols: int = GRID_COLUMNS) -> tuple[int, int]:
    """The first free place for a w×h box: the top row first, then from the left. Below everything if no gap fits."""
    bottom = max((i.y + i.h for i in items), default=0)
    for y in range(bottom):
        for x in range(cols - w + 1):
            if not any(x < i.x + i.w and i.x < x + w and y < i.y + i.h and i.y < y + h for i in items):
                return x, y
    return 0, bottom


async def create_dashboard(
    session: AsyncSession,
    owner_id: uuid.UUID,
    name: str,
    folder: str,
    connection_id: str,
    *,
    insights_on: bool = True,
    schedule: str | None = None,
    next_refresh_at: datetime | None = None,
) -> Dashboard:
    dashboard = Dashboard(
        owner_id=owner_id,
        name=name,
        folder=folder,
        connection_id=connection_id,
        insights_on=insights_on,
        schedule=schedule,
        next_refresh_at=next_refresh_at,
    )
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


async def create_report(
    session: AsyncSession,
    dashboard_id: uuid.UUID,
    saved_query_id: uuid.UUID,
    name: str,
    chart_spec: dict[str, Any] | None,
    grid: dict[str, int],
    refresh_mode: str,
    *,
    status: str,
    last_run_id: uuid.UUID | None = None,
    last_result_id: uuid.UUID | None = None,
    last_refreshed_at: datetime | None = None,
) -> Report:
    report = Report(
        dashboard_id=dashboard_id,
        saved_query_id=saved_query_id,
        name=name,
        chart_spec=chart_spec,
        grid=grid,
        refresh_mode=refresh_mode,
        status=status,
        last_run_id=last_run_id,
        last_result_id=last_result_id,
        last_refreshed_at=last_refreshed_at,
    )
    session.add(report)
    await session.commit()
    await session.refresh(report)  # loads the server defaults
    return report


async def list_reports(session: AsyncSession, dashboard_id: uuid.UUID) -> list[Report]:
    """The dashboard's reports, the oldest first. Their grids say where each one goes."""
    query = select(Report).where(Report.dashboard_id == dashboard_id)
    return list(await session.scalars(query.order_by(Report.created_at)))


async def get_report(session: AsyncSession, id: uuid.UUID) -> Report | None:
    return await session.get(Report, id)


async def update_report(session: AsyncSession, id: uuid.UUID, **fields: Any) -> Report:
    """Change the fields given and commit. Raises LookupError for an unknown id."""
    report = await session.get(Report, id)
    if report is None:
        raise LookupError(f"no report with id {id}")
    for name, value in fields.items():
        setattr(report, name, value)
    await session.commit()
    return report


async def delete_report(session: AsyncSession, id: uuid.UUID) -> None:
    """Delete it with its comments. Its saved query stays."""
    report = await session.get(Report, id)
    if report is not None:
        await session.delete(report)
        await session.commit()


async def set_layout(session: AsyncSession, dashboard_id: uuid.UUID, grids: dict[uuid.UUID, GridItem]) -> None:
    """Move and resize the dashboard's reports. grids has every one of them."""
    for report in await list_reports(session, dashboard_id):
        report.grid = asdict(grids[report.id])
    await session.commit()


async def share_user_ids(session: AsyncSession, dashboard_id: uuid.UUID) -> list[uuid.UUID]:
    return list(
        await session.scalars(select(DashboardShare.user_id).where(DashboardShare.dashboard_id == dashboard_id))
    )


async def shared_users(session: AsyncSession, dashboard_id: uuid.UUID) -> list[User]:
    """The people on the share list, by name."""
    query = select(User).join(DashboardShare, DashboardShare.user_id == User.id)
    return list(await session.scalars(query.where(DashboardShare.dashboard_id == dashboard_id).order_by(User.name)))


async def set_shares(session: AsyncSession, dashboard_id: uuid.UUID, user_ids: list[uuid.UUID]) -> None:
    """Make these people, and nobody else, the share list."""
    await session.execute(
        delete(DashboardShare).where(
            DashboardShare.dashboard_id == dashboard_id, DashboardShare.user_id.not_in(user_ids)
        )
    )
    if user_ids:
        rows = [{"dashboard_id": dashboard_id, "user_id": user_id} for user_id in user_ids]
        await session.execute(insert(DashboardShare).values(rows).on_conflict_do_nothing())
    await session.commit()


async def add_comment(session: AsyncSession, report_id: uuid.UUID, user_id: uuid.UUID, body: str) -> ReportComment:
    comment = ReportComment(report_id=report_id, user_id=user_id, body=body)
    session.add(comment)
    await session.commit()
    await session.refresh(comment)  # loads the server defaults
    return comment


async def list_comments(session: AsyncSession, report_id: uuid.UUID) -> list[tuple[ReportComment, str]]:
    """The report's comments with their authors' names, the oldest first."""
    rows = await session.execute(
        select(ReportComment, User.name)
        .join(User, User.id == ReportComment.user_id)
        .where(ReportComment.report_id == report_id)
        .order_by(ReportComment.created_at)
    )
    return [(comment, name) for comment, name in rows]


async def get_comment(session: AsyncSession, id: uuid.UUID) -> ReportComment | None:
    return await session.get(ReportComment, id)


async def delete_comment(session: AsyncSession, id: uuid.UUID) -> None:
    comment = await session.get(ReportComment, id)
    if comment is not None:
        await session.delete(comment)
        await session.commit()


async def comment_counts(session: AsyncSession, dashboard_id: uuid.UUID) -> dict[uuid.UUID, int]:
    """Report id -> number of comments. A report without comments isn't in it."""
    rows = await session.execute(
        select(ReportComment.report_id, func.count())
        .join(Report, Report.id == ReportComment.report_id)
        .where(Report.dashboard_id == dashboard_id)
        .group_by(ReportComment.report_id)
    )
    return {report_id: count for report_id, count in rows}

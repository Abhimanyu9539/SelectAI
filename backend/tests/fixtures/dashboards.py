"""What the dashboard tests share: dashboards, reports with a real result, share lists and role restrictions."""

import uuid
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from selectai.appdb.models import ConnectionAccess, Dashboard, DashboardShare, Report, SavedQuery, User
from selectai.query.context import query_context_for
from selectai.query.service import QueryService


async def user_by_email(session: AsyncSession, email: str) -> User:
    return (await session.scalars(select(User).where(User.email == email))).one()


async def restrict(session: AsyncSession, role: str, allowed_tables: list[str]) -> None:
    """Let the role see only these tables of PLANT_DB."""
    await session.execute(
        update(ConnectionAccess)
        .where(ConnectionAccess.role == role, ConnectionAccess.connection_id == "plant_db")
        .values(allowed_tables=allowed_tables)
    )
    await session.commit()


async def share_with(session: AsyncSession, dashboard: Dashboard, *users: User) -> None:
    session.add_all([DashboardShare(dashboard_id=dashboard.id, user_id=u.id) for u in users])
    await session.commit()


async def make_dashboard(session: AsyncSession, owner: User, connection_id: str = "plant_db", **fields) -> Dashboard:
    dashboard = Dashboard(owner_id=owner.id, connection_id=connection_id, **{"name": "Morning review", **fields})
    session.add(dashboard)
    await session.commit()
    await session.refresh(dashboard)
    return dashboard


async def make_report(
    session: AsyncSession,
    service: QueryService,
    dashboard: Dashboard,
    owner: User,
    sql: str,
    chart: dict[str, Any] | None = None,
    grid: dict[str, int] | None = None,
) -> Report:
    """A report on a new saved query, with the result of running it as the owner. Without one it stays "new"."""
    saved = SavedQuery(
        id=uuid.uuid4(),
        owner_id=owner.id,
        connection_id=dashboard.connection_id,
        question="How many coils per mill?",
        sql=sql,
        chart_spec=chart,
    )
    session.add(saved)
    await session.flush()
    report = Report(
        dashboard_id=dashboard.id,
        saved_query_id=saved.id,
        name="Coils per mill",
        chart_spec=chart,
        grid=grid or {"x": 0, "y": 0, "w": 6, "h": 6},
    )
    session.add(report)
    await session.commit()

    ctx = await query_context_for(
        session, owner.id, owner.role, dashboard.connection_id, saved_query_id=saved.id, report_id=report.id
    )
    outcome = await service.run(ctx, sql)
    if outcome.status == "ok":
        report.status = "ok"
        report.last_run_id = outcome.run_id
        report.last_result_id = uuid.UUID(outcome.result.result_id)
        report.last_refreshed_at = func.now()
        await session.commit()
    await session.refresh(report)
    return report

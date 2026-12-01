"""Refreshing a report: rerun its saved SQL as the dashboard's owner, then store what came of it and an insight.

Callers claim a report first, so two refreshes of the same one don't run at once. The owner's access and scan limit
are read again for every refresh, and the SQL goes through every QueryService check like any other query.
"""

import asyncio
import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import anthropic
from sqlalchemy import or_, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from selectai.agent.specs import ChartSpec
from selectai.appdb.models import Dashboard, Report, User
from selectai.appdb.saved_queries import get_saved_query
from selectai.config import Settings
from selectai.connections.registry import NoAccess
from selectai.dashboards.insight import write_insight
from selectai.dashboards.store import get_dashboard, get_report, update_report
from selectai.query.context import query_context_for
from selectai.query.estimate import describe_duration
from selectai.query.results import QueryResult
from selectai.query.service import QueryContext, QueryService, RunOutcome

log = logging.getLogger(__name__)

INSIGHT_TIMEOUT_S = 60  # the report stays "refreshing" until its insight is written
OWNER_OFF = "The dashboard owner's account is turned off."
OWNER_WITHOUT_ACCESS = "The dashboard owner no longer has access to this database."
DATABASE_OFF = "This database is turned off."
REMOVED = "removed"


class OwnerCantRun(Exception):
    """Why the dashboard's owner can't run any query on its database now."""


@dataclass(frozen=True)
class RefreshDeps:
    session_factory: async_sessionmaker[AsyncSession]
    service: QueryService  # with InlineDispatcher in the worker: a Celery task must not wait for another one
    client: anthropic.AsyncAnthropic | None
    settings: Settings


async def claim_for_refresh(
    session: AsyncSession, report_ids: list[uuid.UUID], now: datetime, stale_after_s: int
) -> list[uuid.UUID]:
    """Mark the reports as refreshing, and return the ones that weren't already.

    One that started more than stale_after_s ago counts as free: its worker must have crashed.
    """
    free = or_(Report.status != "refreshing", Report.refresh_started_at < now - timedelta(seconds=stale_after_s))
    claimed = await session.scalars(
        update(Report)
        .where(Report.id.in_(report_ids), free)
        .values(status="refreshing", refresh_started_at=now)
        .returning(Report.id)
    )
    ids = list(claimed)
    await session.commit()
    return ids


async def refresh_report(deps: RefreshDeps, report_id: uuid.UUID) -> str:
    """Refresh a claimed report and return its new status, or "removed" if someone removed it meanwhile.

    Any status but "ok" keeps the result the report had.
    """
    changes = await _rerun(deps, report_id)
    if changes is None:
        return REMOVED
    async with deps.session_factory() as session:
        try:
            await update_report(session, report_id, refresh_started_at=None, **changes)
        except LookupError:  # removed while its query ran
            return REMOVED
    return changes["status"]


def approval_detail(o: RunOutcome) -> dict[str, Any]:
    """What the owner reads before approving an over-limit report. Without SQL, so staff may see it."""
    return {
        "rows_scanned_estimate": o.rows_scanned_estimate,
        "scan_limit": o.scan_limit,
        "estimated_time": describe_duration(o.estimated_seconds),
        "tables": o.tables,
    }


async def owner_context(session: AsyncSession, dashboard: Dashboard, report: Report) -> QueryContext:
    """What the report's query runs in: the dashboard owner's access as it is now. Raises OwnerCantRun."""
    owner = await session.get(User, dashboard.owner_id)
    if not owner.is_active:
        raise OwnerCantRun(OWNER_OFF)
    try:
        ctx = await query_context_for(
            session,
            owner.id,
            owner.role,
            dashboard.connection_id,
            saved_query_id=report.saved_query_id,
            report_id=report.id,
        )
    except NoAccess:
        raise OwnerCantRun(OWNER_WITHOUT_ACCESS) from None
    if ctx.connection.status == "disabled":
        raise OwnerCantRun(DATABASE_OFF)
    return ctx


async def _rerun(deps: RefreshDeps, report_id: uuid.UUID) -> dict[str, Any] | None:
    """Run the report's saved SQL as the owner. Returns the report fields to change, or None without a report."""
    async with deps.session_factory() as session:  # closed before the query, which can take minutes
        report = await get_report(session, report_id)
        if report is None:
            return None
        dashboard = await get_dashboard(session, report.dashboard_id)
        saved = await get_saved_query(session, report.saved_query_id)
        try:
            ctx = await owner_context(session, dashboard, report)
        except OwnerCantRun as e:
            return _failed(str(e))

    outcome = await deps.service.run(ctx, saved.sql)
    if outcome.status == "needs_approval":
        return {"status": "needs_approval", "status_detail": approval_detail(outcome)}
    if outcome.status != "ok":
        return _failed(outcome.reason)
    return {
        "status": "ok",
        "status_detail": None,
        "last_run_id": outcome.run_id,
        "last_result_id": uuid.UUID(outcome.result.result_id),
        "last_refreshed_at": datetime.now(UTC),
        "insight": await _insight(deps, dashboard, report, outcome.result),
    }


async def _insight(deps: RefreshDeps, dashboard: Dashboard, report: Report, result: QueryResult) -> str | None:
    """The line about the new result, or None. A model call that fails or hangs never fails the refresh."""
    if not dashboard.insights_on or deps.client is None:
        return None
    try:
        chart = ChartSpec.model_validate(report.chart_spec) if report.chart_spec else None
        async with asyncio.timeout(INSIGHT_TIMEOUT_S):
            return await write_insight(deps.client, report.name, chart, result, deps.settings)
    except Exception:
        log.warning("No insight for report %s", report.id, exc_info=True)
        return None


def _failed(reason: str) -> dict[str, Any]:
    return {"status": "failed", "status_detail": {"reason": reason}}

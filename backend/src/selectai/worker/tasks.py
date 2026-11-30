"""The Celery tasks. They are sync, so each runs its async work in a fresh event loop."""

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

import redis.asyncio as aioredis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from selectai.agent.gateway import make_client
from selectai.appdb.models import Report
from selectai.appdb.session import make_engine, session_factory
from selectai.config import get_settings
from selectai.dashboards.refresh import RefreshDeps, claim_for_refresh, refresh_report
from selectai.dashboards.schedule import due_dashboards
from selectai.query.dispatch import InlineDispatcher, run_query
from selectai.query.runner import QueryFailed, QueryTimeout
from selectai.query.service import QueryService
from selectai.query.store import ResultStore
from selectai.worker.celery_app import celery_app
from selectai.worker.purge import purge_expired


def _run_with_app_db[T](work: Callable[[async_sessionmaker[AsyncSession]], Awaitable[T]]) -> T:
    """Run work(session_factory) on the app database in a new event loop, then close the engine."""

    async def main() -> T:
        engine = make_engine(get_settings().app_db_url)
        try:
            return await work(session_factory(engine))
        finally:
            await engine.dispose()

    # psycopg's async mode needs a selector event loop; Windows defaults to Proactor.
    return asyncio.run(main(), loop_factory=asyncio.SelectorEventLoop)


@celery_app.task(name="selectai.run_approved_query")
def run_approved_query(connection_id: str, final_sql: str) -> dict[str, Any]:
    """Run an approved over-limit query. The URL is looked up here, so it never travels through Redis."""
    settings = get_settings()
    try:
        result = _run_with_app_db(
            lambda sf: run_query(sf, settings, connection_id, final_sql, settings.approved_timeout_s))
    except QueryTimeout as e:
        return {"error": "timeout", "message": str(e)}
    except QueryFailed as e:
        return {"error": "failed", "message": str(e)}
    return result.model_dump(mode="json")


# A refresh still queued when its claim runs out is dropped: by then the report may have been queued again.
# The result is ignored because nobody reads it: the report itself says how the refresh went.
@celery_app.task(name="selectai.refresh_report", expires=get_settings().refresh_stale_after_s, ignore_result=True)
def refresh_report_task(report_id: str) -> str:
    """Refresh a claimed report. Returns what refresh_report does, for the worker's log."""
    settings = get_settings()

    async def refresh(sf: async_sessionmaker[AsyncSession]) -> str:
        async with aioredis.from_url(settings.redis_url) as redis, make_client(settings) as client:
            store = ResultStore(redis, sf, settings.result_cache_ttl_s)
            service = QueryService(sf, store, settings, InlineDispatcher(sf, settings))
            return await refresh_report(RefreshDeps(sf, service, client, settings), uuid.UUID(report_id))

    return _run_with_app_db(refresh)


@celery_app.task(name="selectai.refresh_due_dashboards", ignore_result=True)
def refresh_due_dashboards() -> int:
    """Queue a refresh of every report on the dashboards that are due, except the manual ones. Returns how many."""
    settings = get_settings()

    async def claim(sf: async_sessionmaker[AsyncSession]) -> list[uuid.UUID]:
        now = datetime.now(UTC)
        async with sf() as session:
            due = await due_dashboards(session, now, settings.app_timezone)
            reports = await session.scalars(
                select(Report.id).where(Report.dashboard_id.in_(due), Report.refresh_mode == "with_dashboard")
            )
            return await claim_for_refresh(session, list(reports), now, settings.refresh_stale_after_s)

    claimed = _run_with_app_db(claim)
    for report_id in claimed:
        refresh_report_task.delay(str(report_id))
    return len(claimed)


@celery_app.task(name="selectai.purge_expired")
def purge_expired_task() -> dict[str, int]:
    """The nightly purge, on the retention window from settings."""
    retention_days = get_settings().retention_days

    async def purge(sf: async_sessionmaker[AsyncSession]) -> dict[str, int]:
        async with sf() as session:
            return await purge_expired(session, datetime.now(UTC), retention_days)

    return _run_with_app_db(purge)

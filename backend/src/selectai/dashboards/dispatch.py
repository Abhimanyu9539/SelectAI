"""Where report refreshes run: on the Celery worker, or in this process for tests. Claim the reports first."""

import asyncio
import uuid
from typing import Protocol

from selectai.dashboards.refresh import RefreshDeps, refresh_report
from selectai.worker.tasks import refresh_report_task


class ReportDispatcher(Protocol):
    async def enqueue(self, report_ids: list[uuid.UUID]) -> None:
        """Start refreshing these claimed reports."""
        ...


class InlineReportDispatcher:
    """Refreshes the reports in this process, one after the other, before enqueue returns. Used by tests."""

    def __init__(self, deps: RefreshDeps):
        self.deps = deps

    async def enqueue(self, report_ids: list[uuid.UUID]) -> None:
        for report_id in report_ids:
            await refresh_report(self.deps, report_id)


class CeleryReportDispatcher:
    """Sends one task per report to the worker, and doesn't wait for them."""

    async def enqueue(self, report_ids: list[uuid.UUID]) -> None:
        # In a thread: delay() talks to Redis, and in eager mode it runs the task itself.
        await asyncio.to_thread(lambda: [refresh_report_task.delay(str(id)) for id in report_ids])

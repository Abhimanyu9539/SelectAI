"""Runs approved over-limit queries on the Celery worker. The API uses wait_s = approved_timeout_s + 30."""

import asyncio

from celery.exceptions import TimeoutError as CeleryTimeoutError

from selectai.query.results import QueryResult
from selectai.query.runner import QueryFailed, QueryTimeout
from selectai.worker.tasks import run_approved_query


class CeleryDispatcher:
    """ApprovedQueryDispatcher on Celery. Every failure becomes QueryTimeout or QueryFailed."""

    def __init__(self, wait_s: int):
        self.wait_s = wait_s

    async def run_approved(self, connection_id: str, final_sql: str) -> QueryResult:
        try:
            # delay() also runs in the thread: it talks to Redis, and in eager mode it runs the task itself.
            out = await asyncio.to_thread(
                lambda: run_approved_query.delay(connection_id, final_sql).get(timeout=self.wait_s))
        except CeleryTimeoutError:
            raise QueryTimeout(f"No answer from the worker within {self.wait_s} seconds.") from None
        except Exception as e:
            raise QueryFailed(f"The worker couldn't run the query ({type(e).__name__}).") from None
        if out.get("error") == "timeout":
            raise QueryTimeout(out["message"])
        if out.get("error") == "failed":
            raise QueryFailed(out["message"])
        return QueryResult.model_validate(out)

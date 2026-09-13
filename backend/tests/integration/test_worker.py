"""The Celery worker's tasks, run in-process with task_always_eager against the test app database."""

import asyncio

import pytest
from celery.exceptions import TimeoutError as CeleryTimeoutError

import selectai.worker.dispatch as worker_dispatch
import selectai.worker.tasks as tasks
from selectai.config import get_settings
from selectai.connections.registry import seed_connections
from selectai.query.results import QueryResult
from selectai.query.runner import QueryFailed, QueryTimeout
from selectai.worker.celery_app import celery_app
from selectai.worker.dispatch import CeleryDispatcher

pytestmark = pytest.mark.integration


@pytest.fixture
def eager():
    celery_app.conf.task_always_eager = True
    yield
    celery_app.conf.task_always_eager = False


@pytest.fixture
async def worker_settings(db, app_db, monkeypatch):
    """Seeded connections in the test app database, and the worker pointed at it instead of the dev database."""
    await seed_connections(db, get_settings())
    settings = get_settings().model_copy(update={"app_db_url": app_db})
    monkeypatch.setattr(tasks, "get_settings", lambda: settings)
    return settings


async def test_dispatcher_runs_an_approved_query_through_the_task(eager, worker_settings):
    result = await CeleryDispatcher(330).run_approved("plant_db", "SELECT mill_code FROM mills LIMIT 1001")
    assert isinstance(result, QueryResult)
    assert result.rows == [["M1"], ["M2"], ["M3"], ["M4"]]
    assert not result.truncated


async def test_a_database_error_becomes_query_failed(eager, worker_settings):
    with pytest.raises(QueryFailed, match="nope"):
        await CeleryDispatcher(330).run_approved("plant_db", "SELECT nope FROM mills")


async def test_the_approved_timeout_applies_in_the_worker(eager, worker_settings):
    worker_settings.approved_timeout_s = 1
    with pytest.raises(QueryTimeout):
        await CeleryDispatcher(330).run_approved("plant_db", "SELECT pg_sleep(5)")


async def test_an_unknown_connection_becomes_query_failed(eager, worker_settings):
    with pytest.raises(QueryFailed):
        await CeleryDispatcher(330).run_approved("no_such_db", "SELECT 1")


class _FakeTask:
    """Stands in for run_approved_query: delay() returns a result whose get() raises, or raises itself."""

    def __init__(self, get_error=None, delay_error=None):
        self.get_error, self.delay_error = get_error, delay_error

    def delay(self, *args):
        if self.delay_error:
            raise self.delay_error
        return self

    def get(self, timeout):
        raise self.get_error


async def test_no_answer_within_wait_s_becomes_query_timeout(monkeypatch):
    monkeypatch.setattr(worker_dispatch, "run_approved_query", _FakeTask(get_error=CeleryTimeoutError("timed out")))
    with pytest.raises(QueryTimeout):
        await CeleryDispatcher(1).run_approved("plant_db", "SELECT 1")


async def test_a_broker_error_becomes_query_failed(monkeypatch):
    monkeypatch.setattr(worker_dispatch, "run_approved_query", _FakeTask(delay_error=ConnectionError("refused")))
    with pytest.raises(QueryFailed):
        await CeleryDispatcher(1).run_approved("plant_db", "SELECT 1")


async def test_purge_task_returns_the_counts(eager, worker_settings):
    # Eager tasks run inside .delay(); the task calls asyncio.run, so keep it off this test's event loop.
    counts = await asyncio.to_thread(lambda: tasks.purge_expired_task.delay().get(timeout=30))
    assert counts == {"conversations": 0, "query_runs": 0}

import asyncio
from argparse import Namespace
from contextlib import AsyncExitStack, nullcontext
from pathlib import Path

import httpx
import pytest
import redis.asyncio as aioredis
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

from selectai.appdb.models import Base
from selectai.appdb.session import make_engine, session_factory
from selectai.config import get_settings
from selectai.dashboards.dispatch import InlineReportDispatcher
from selectai.dashboards.refresh import RefreshDeps
from selectai.query.dispatch import InlineDispatcher
from selectai.query.service import QueryService
from selectai.query.store import ResultStore
from selectai.worker import tasks
from selectai.worker.celery_app import celery_app
from tests.fakes import FakeAnthropic
from tests.fixtures.agent import agent_factory
from tests.fixtures.api import make_app, seed_api_data, serve

MIGRATIONS = Path(__file__).resolve().parents[2] / "migrations"


def pytest_asyncio_loop_factories(config, item):
    # psycopg's async mode can't run on Windows' default ProactorEventLoop.
    return {"selector": asyncio.SelectorEventLoop}


@pytest.fixture(scope="session")
def app_db() -> str:
    """Empty the test app database, migrate it to head and return its URL."""
    url = get_settings().test_app_db_url
    engine = create_engine(url)
    try:
        with engine.begin() as conn:
            conn.execute(text("DROP SCHEMA public CASCADE"))
            conn.execute(text("CREATE SCHEMA public"))
    finally:
        engine.dispose()

    # Same as `alembic -x url=<url> upgrade head`, without alembic.ini's logging setup.
    cfg = Config(cmd_opts=Namespace(x=[f"url={url}"]))
    cfg.set_main_option("script_location", str(MIGRATIONS))
    command.upgrade(cfg, "head")
    return url


@pytest.fixture
async def db(app_db):
    """A session on the test app database. Every table is emptied after the test."""
    engine = make_engine(app_db)
    async with session_factory(engine)() as session:
        yield session
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    await engine.dispose()


@pytest.fixture
async def api(db, app_db, service):
    """await api(client=None, **settings): an httpx client on a started app.

    The app runs on the test app database with InlineDispatcher and tracing off, and refreshes reports before it
    replies. Its model client is `client`, or a FakeAnthropic with an empty script. The app shuts down when the
    test ends.
    """
    async with AsyncExitStack() as stack:

        async def start(client=None, **settings_overrides) -> httpx.AsyncClient:
            client = client or FakeAnthropic([])
            refreshes = InlineReportDispatcher(RefreshDeps(service.session_factory, service, client, service.settings))
            app = make_app(
                app_db, session_factory(db.bind), client, refreshes, **settings_overrides
            )
            return await stack.enter_async_context(serve(app))

        yield start


@pytest.fixture
async def setup(db):
    """Three users (admin, staff, other admin), both connections, PLANT_DB's synced schema, and a staff
    scan limit that BIG goes over."""
    await seed_api_data(db)


@pytest.fixture
async def service(db):
    """The real QueryService on PLANT_DB, with approved queries run in this process."""
    settings, sf = get_settings(), session_factory(db.bind)
    client = aioredis.Redis.from_url(settings.redis_url)
    yield QueryService(sf, ResultStore(client, sf, ttl_s=60), settings, InlineDispatcher(sf, settings))
    await client.aclose()


@pytest.fixture
def eager_worker(app_db, monkeypatch):
    """Tasks run when they are sent, on the test app database instead of the dev database.

    Their model client is a FakeAnthropic with an empty script, so a refresh never calls the paid model.
    """
    settings = get_settings().model_copy(update={"app_db_url": app_db})
    monkeypatch.setattr(tasks, "get_settings", lambda: settings)
    monkeypatch.setattr(tasks, "make_client", lambda settings: nullcontext(FakeAnthropic([])))
    celery_app.conf.task_always_eager = True
    yield
    celery_app.conf.task_always_eager = False


@pytest.fixture
async def make_agent(db):
    """make_agent(script, run_outcomes=None, check_outcomes=None, **settings): a new conversation and its Agent."""
    return await agent_factory(db)

import asyncio
from argparse import Namespace
from contextlib import AsyncExitStack
from pathlib import Path

import httpx
import pytest
from alembic import command
from alembic.config import Config
from asgi_lifespan import LifespanManager
from sqlalchemy import create_engine, text

from selectai.api.app import create_app
from selectai.appdb.models import Base
from selectai.appdb.session import make_engine, session_factory
from selectai.config import get_settings
from selectai.query.dispatch import InlineDispatcher
from tests.fakes import FakeAnthropic
from tests.fixtures.agent import agent_factory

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
async def api(db, app_db):
    """await api(client=None, **settings): an httpx client on a started app.

    The app runs on the test app database with InlineDispatcher and tracing off. Its model client is
    `client`, or a FakeAnthropic with an empty script. The app shuts down when the test ends.
    """
    async with AsyncExitStack() as stack:

        async def start(client=None, **settings_overrides) -> httpx.AsyncClient:
            settings = get_settings().model_copy(
                update={
                    "app_db_url": app_db,
                    "tracing_enabled": False,
                    **settings_overrides,
                }
            )
            app = create_app(
                settings,
                client=client or FakeAnthropic([]),
                dispatcher=InlineDispatcher(session_factory(db.bind), settings),
            )
            await stack.enter_async_context(LifespanManager(app))
            return await stack.enter_async_context(
                httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=app), base_url="http://test"
                )
            )

        yield start


@pytest.fixture
async def make_agent(db):
    """make_agent(script, run_outcomes=None, check_outcomes=None, **settings): a new conversation and its Agent."""
    return await agent_factory(db)

import asyncio
from argparse import Namespace
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

from selectai.appdb.models import Base
from selectai.appdb.session import make_engine, session_factory
from selectai.config import get_settings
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
async def make_agent(db):
    """make_agent(script, run_outcomes=None, check_outcomes=None, **settings): a new conversation and its Agent."""
    return await agent_factory(db)

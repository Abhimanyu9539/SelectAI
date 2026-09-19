"""The API app as the integration tests run it, and an httpx client on it."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from asgi_lifespan import LifespanManager
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from selectai.api.app import create_app
from selectai.config import get_settings
from selectai.query.dispatch import InlineDispatcher
from tests.fakes import FakeAnthropic


def make_app(
    app_db: str,
    sf: async_sessionmaker[AsyncSession],
    client=None,
    **settings_overrides,
) -> FastAPI:
    """The app on the test app database, with InlineDispatcher and tracing off.

    Its model client is `client`, or a FakeAnthropic with an empty script.
    """
    settings = get_settings().model_copy(
        update={"app_db_url": app_db, "tracing_enabled": False, **settings_overrides}
    )
    return create_app(
        settings,
        client=client or FakeAnthropic([]),
        dispatcher=InlineDispatcher(sf, settings),
    )


@asynccontextmanager
async def serve(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    """Start the app, and give a client on it. Leaving the block shuts the app down."""
    async with (
        LifespanManager(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as http,
    ):
        yield http

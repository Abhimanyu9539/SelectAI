"""The FastAPI app. Run it with `uvicorn --factory selectai.api.app:create_app --reload --loop asyncio:SelectorEventLoop --port 8000`.

Paths have no /api prefix: the Next.js app forwards /api/:path* here, so the browser sees one origin.
"""

import asyncio
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import redis.asyncio as aioredis
from fastapi import FastAPI

from selectai.agent.events import EventBus
from selectai.agent.gateway import make_client
from selectai.agent.loop import Agent
from selectai.agent.store import ConversationStore
from selectai.api.routes import (
    access,
    auth,
    comments,
    connections,
    conversations,
    dashboards,
    events,
    examples,
    feedback,
    glossary,
    queries,
    reports,
    results,
    saved_queries,
    share,
    users,
)
from selectai.api.routes import settings as settings_routes
from selectai.appdb.session import make_engine, session_factory
from selectai.config import Settings, get_settings
from selectai.dashboards.dispatch import CeleryReportDispatcher, ReportDispatcher
from selectai.observability.tracing import setup_tracing
from selectai.query.dispatch import ApprovedQueryDispatcher
from selectai.query.service import QueryService
from selectai.query.store import ResultStore
from selectai.worker.dispatch import CeleryDispatcher

RESTARTED = "Select AI restarted while answering. Ask again."


def create_app(
    settings: Settings | None = None,
    *,
    client=None,
    dispatcher: ApprovedQueryDispatcher | None = None,
    report_dispatcher: ReportDispatcher | None = None,
) -> FastAPI:
    """The app. Tests pass in a FakeAnthropic client and dispatchers that run in this process."""
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = make_engine(settings.app_db_url)
        sf = session_factory(engine)
        redis = aioredis.from_url(settings.redis_url)
        results = ResultStore(redis, sf, settings.result_cache_ttl_s)
        query_service = QueryService(
            sf,
            results,
            settings,
            dispatcher or CeleryDispatcher(settings.approved_timeout_s + 30),
        )
        store = ConversationStore(sf)
        bus = EventBus()
        agent = Agent(client or make_client(settings), settings, store, bus)
        setup_tracing(settings, "selectai-api")
        # No turn can be running in a process that is only starting, so any marked running was cut off.
        await store.fail_stuck_running(RESTARTED)

        app.state.settings = settings
        app.state.engine = engine
        app.state.session_factory = sf
        app.state.redis = redis
        app.state.results = results
        app.state.query_service = query_service
        app.state.report_dispatcher = report_dispatcher or CeleryReportDispatcher()
        app.state.store = store
        app.state.bus = bus
        app.state.agent = agent
        # Background turns, held here so they aren't garbage-collected while they run.
        app.state.turns: set[asyncio.Task] = set()
        # Approved direct runs that haven't ended yet: run_id -> the user who started it.
        app.state.pending_runs: dict[uuid.UUID, uuid.UUID] = {}
        yield
        # A turn still running is cut off. Its conversation stays running until the next start fails it.
        turns = list(app.state.turns)
        for task in turns:
            task.cancel()
        await asyncio.gather(*turns, return_exceptions=True)
        await redis.aclose()
        await engine.dispose()

    app = FastAPI(title="Select AI", lifespan=lifespan)
    app.include_router(auth.router)
    app.include_router(conversations.router)
    app.include_router(events.router)
    app.include_router(results.router)
    app.include_router(share.router)
    app.include_router(saved_queries.router)
    app.include_router(queries.router)
    app.include_router(dashboards.router)
    app.include_router(reports.router)
    app.include_router(comments.router)
    app.include_router(feedback.router)
    app.include_router(connections.router)
    app.include_router(users.router)
    app.include_router(users.lookup_router)
    app.include_router(access.router)
    app.include_router(glossary.router)
    app.include_router(examples.router)
    app.include_router(settings_routes.router)
    return app

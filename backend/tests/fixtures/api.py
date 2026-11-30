"""The API app as the integration tests run it, an httpx client on it, and what the API tests share:
users, scripted pauses, and helpers to sign in, ask and wait.
"""

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import anthropic
import httpx
from asgi_lifespan import LifespanManager
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from selectai.api.app import create_app
from selectai.appdb.accounts import create_user
from selectai.catalog.sync import sync_schema
from selectai.config import get_settings
from selectai.connections.registry import seed_connections, set_scan_limit
from selectai.dashboards.dispatch import ReportDispatcher
from selectai.query.dispatch import InlineDispatcher
from tests.fakes import FakeAnthropic, msg
from tests.fixtures.agent import QUESTION, answer_msg, tool_use


def make_app(
    app_db: str,
    sf: async_sessionmaker[AsyncSession],
    client=None,
    report_dispatcher: ReportDispatcher | None = None,
    **settings_overrides,
) -> FastAPI:
    """The app on the test app database, with InlineDispatcher and tracing off.

    Its model client is `client`, or a FakeAnthropic with an empty script. Pass a report_dispatcher if the test
    refreshes a report: the default sends a real Celery job.
    """
    settings = get_settings().model_copy(
        update={"app_db_url": app_db, "tracing_enabled": False, **settings_overrides}
    )
    return create_app(
        settings,
        client=client or FakeAnthropic([]),
        dispatcher=InlineDispatcher(sf, settings),
        report_dispatcher=report_dispatcher,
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


PASSWORD = "correct-horse-battery"
ADMIN, STAFF, OTHER = "admin@local.test", "staff@local.test", "other@local.test"
BIG = "SELECT event_id FROM coil_events"  # about 138,240 rows scanned: over the staff limit below
NARROWER = "SELECT event_id FROM coil_events WHERE coil_id = 1"
SQL_KEYS = {"sql", "final_sql", "narrower_sql"}

CLARIFY = msg(
    tool_use(
        "c1",
        "ask_user",
        question="Which scrap do you mean?",
        options=[
            {
                "label": "Slab rejections",
                "detail": "Slabs rejected at the caster",
                "tables": ["slab_rejections"],
            },
            {
                "label": "Coil downgrades",
                "detail": "Coils downgraded at inspection",
                "tables": ["coils"],
            },
        ],
    ),
    stop_reason="tool_use",
)
GO_AHEAD = msg(
    tool_use(
        "g1",
        "request_go_ahead",
        sql=BIG,
        reason="It reads every coil event.",
        narrower_sql=NARROWER,
        narrower_label="Only coil 1",
    ),
    stop_reason="tool_use",
)


def answer_with_last_result(answer: dict):
    """A script item: the final answer, pointing at the result the last run_sql in the request made."""

    def respond(request: dict) -> anthropic.types.Message:
        for message in reversed(request["messages"]):
            for block in message["content"]:
                if block.get("type") == "tool_result":
                    content = json.loads(block["content"])
                    if "result_id" in content:
                        return answer_msg({**answer, "result_id": content["result_id"]})
        raise AssertionError("no run_sql result in the request")

    return respond


def sql_keys_in(data) -> list[str]:
    """Every key named like SQL anywhere in the JSON value."""
    if isinstance(data, dict):
        found = [k for k in data if k in SQL_KEYS]
        return found + [k for v in data.values() for k in sql_keys_in(v)]
    if isinstance(data, list):
        return [k for v in data for k in sql_keys_in(v)]
    return []


async def seed_api_data(db) -> None:
    """Three users, both connections, PLANT_DB's synced schema, and a staff scan limit that BIG goes over."""
    settings = get_settings()
    for email, role in [(ADMIN, "admin"), (STAFF, "staff"), (OTHER, "admin")]:
        await create_user(db, email, email.split("@")[0].title(), role, PASSWORD)
    await seed_connections(db, settings)
    await sync_schema(db, "plant_db", settings.plant_db_ro_url)
    await set_scan_limit(db, "staff", "plant_db", 50_000)


async def login(http, email):
    r = await http.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200
    return r


async def start(http, question=QUESTION, connection_id="plant_db") -> str:
    r = await http.post(
        "/conversations", json={"question": question, "connection_id": connection_id}
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def wait_for(http, cid, *statuses):
    """GET the conversation every 50 ms until its status is one of these; fail after 5 s."""
    async with asyncio.timeout(5):
        while True:
            r = await http.get(f"/conversations/{cid}")
            if r.json()["status"] in statuses:
                return r
            await asyncio.sleep(0.05)


async def poll_run(http, run_id) -> dict:
    """GET an approved run every 100 ms until it has ended; fail after 10 s."""
    async with asyncio.timeout(10):
        while True:
            r = await http.get(f"/query-runs/{run_id}")
            assert r.status_code == 200, r.text
            if r.json()["status"] != "running":
                return r.json()
            await asyncio.sleep(0.1)

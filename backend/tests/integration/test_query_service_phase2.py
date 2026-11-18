"""QueryService additions for phase 2: tables on every run, a caller-chosen run id, the saved query behind a run,
and what an approval prompt needs."""

import uuid
from dataclasses import replace

import pytest
import redis.asyncio as aioredis
from sqlalchemy import func, select

from selectai.agent.store import ConversationStore
from selectai.appdb.accounts import create_user
from selectai.appdb.models import QueryRun, SavedQuery
from selectai.appdb.session import session_factory
from selectai.config import get_settings
from selectai.connections.registry import AccessPolicy, get_connection, seed_connections
from selectai.query.dispatch import InlineDispatcher
from selectai.query.service import QueryContext, QueryService
from selectai.query.store import ResultStore
from tests.fixtures.catalog import catalog_from_files

pytestmark = pytest.mark.integration

JOIN = "SELECT c.coil_number, m.name FROM coils c JOIN mills m ON m.mill_id = c.mill_id"
BIG = "SELECT event_id FROM coil_events"  # ~138,240 rows scanned


@pytest.fixture
async def redis_client():
    client = aioredis.Redis.from_url(get_settings().redis_url)
    yield client
    await client.aclose()


@pytest.fixture
async def setup(db, redis_client):
    """Seeded connections, a user, and a factory for (service, context) on PLANT_DB."""
    await seed_connections(db, get_settings())
    user = await create_user(
        db, "admin@local.test", "Admin", "admin", "correct-horse-battery"
    )
    sf = session_factory(db.bind)
    settings = get_settings()
    service = QueryService(
        sf,
        ResultStore(redis_client, sf, ttl_s=60),
        settings,
        InlineDispatcher(sf, settings),
    )
    connection = await get_connection(db, "plant_db")

    def make(
        scan_limit=5_000_000, conversation_id=None
    ) -> tuple[QueryService, QueryContext]:
        ctx = QueryContext(
            user_id=user.id,
            role="admin",
            connection=connection,
            catalog=catalog_from_files("plant_db"),
            policy=AccessPolicy(None, frozenset(), scan_limit),
            conversation_id=conversation_id,
        )
        return service, ctx

    make.user = user
    make.session_factory = sf
    return make


async def run_row(db, run_id) -> QueryRun:
    return await db.scalar(
        select(QueryRun)
        .where(QueryRun.id == run_id)
        .execution_options(populate_existing=True)
    )


async def test_run_and_check_store_the_tables_read(db, setup):
    service, ctx = setup()

    ran = await service.run(ctx, JOIN)
    checked = await service.check(ctx, JOIN)

    assert ran.status == "ok"
    assert ran.tables == ["coils", "mills"]
    assert (await run_row(db, ran.run_id)).tables == ["coils", "mills"]
    assert (await run_row(db, checked.run_id)).tables == ["coils", "mills"]


async def test_a_query_that_does_not_parse_stores_no_tables(db, setup):
    service, ctx = setup()

    out = await service.run(ctx, "DELETE FROM mills")

    assert out.status == "rejected"
    assert out.tables == [] and out.estimated_seconds is None and out.scan_limit is None
    assert (await run_row(db, out.run_id)).tables == []


async def test_needs_approval_carries_what_the_approval_prompt_needs(setup):
    service, ctx = setup(scan_limit=1_000)

    out = await service.run(ctx, BIG)

    assert out.status == "needs_approval"
    assert out.tables == ["coil_events"]
    assert out.estimated_seconds > 0
    assert out.scan_limit == 1_000


async def test_run_uses_the_given_run_id(db, setup):
    service, ctx = setup()
    run_id = uuid.uuid4()

    out = await service.run(ctx, "SELECT mill_code FROM mills", run_id=run_id)

    assert out.run_id == run_id
    assert (await run_row(db, run_id)).status == "ok"
    assert await db.scalar(select(func.count()).select_from(QueryRun)) == 1


async def test_the_saved_query_id_is_stored_on_the_run(db, setup):
    service, ctx = setup()
    saved = SavedQuery(
        owner_id=setup.user.id,
        connection_id="plant_db",
        question="Mill codes",
        sql="SELECT mill_code FROM mills",
    )
    db.add(saved)
    await db.commit()

    out = await service.run(replace(ctx, saved_query_id=saved.id), saved.sql)

    assert (await run_row(db, out.run_id)).saved_query_id == saved.id


async def test_tables_used_is_the_union_over_the_conversations_ok_runs(setup):
    store = ConversationStore(setup.session_factory)
    cid = await store.create(setup.user.id, "plant_db", "Coils by mill")
    service, ctx = setup(conversation_id=cid)
    _, low_limit_ctx = setup(scan_limit=1_000, conversation_id=cid)

    assert (await service.run(ctx, JOIN)).status == "ok"
    assert (
        await service.run(ctx, "SELECT grade_code FROM steel_grades")
    ).status == "ok"
    # Over the scan limit, so it never ran: its table isn't part of any answer.
    assert (await service.run(low_limit_ctx, BIG)).status == "needs_approval"

    assert await store.tables_used(cid) == {"coils", "mills", "steel_grades"}

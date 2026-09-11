"""QueryService end to end: test app database, real Redis, PLANT_DB from the small build (Task 10)."""

import uuid

import pytest
import redis.asyncio as aioredis
from sqlalchemy import func, select

from selectai.appdb.models import Connection, QueryRun
from selectai.appdb.session import session_factory
from selectai.config import get_settings
from selectai.connections.registry import AccessPolicy, get_connection, seed_connections
from selectai.query.dispatch import InlineDispatcher
from selectai.query.results import build_result
from selectai.query.service import QueryContext, QueryService
from selectai.query.store import ResultStore
from tests.fixtures.catalog import catalog_from_files

pytestmark = pytest.mark.integration

BIG = "SELECT event_id FROM coil_events"  # ~138,240 rows scanned


@pytest.fixture
async def redis_client():
    client = aioredis.Redis.from_url(get_settings().redis_url)
    yield client
    await client.aclose()


@pytest.fixture
async def setup(db, redis_client):
    """Seeded connections, and a factory for (service, context) with chosen settings and scan limit."""
    await seed_connections(db, get_settings())
    sf = session_factory(db.bind)
    store = ResultStore(redis_client, sf, ttl_s=60)
    connection = await get_connection(db, "plant_db")

    def make(scan_limit=5_000_000, user_id=None, dispatcher=None, **settings_overrides):
        settings = get_settings().model_copy(update=settings_overrides)
        service = QueryService(sf, store, settings, dispatcher or InlineDispatcher(sf, settings))
        ctx = QueryContext(
            user_id=user_id or uuid.uuid4(), role="admin", connection=connection,
            catalog=catalog_from_files("plant_db"), policy=AccessPolicy(None, frozenset(), scan_limit),
            conversation_id=None,
        )
        return service, ctx

    return make, store


async def run_row(db, run_id) -> QueryRun:
    return await db.scalar(select(QueryRun).where(QueryRun.id == run_id).execution_options(populate_existing=True))


async def count_runs(db) -> int:
    return await db.scalar(select(func.count()).select_from(QueryRun))


async def test_check_rejects_a_delete(db, setup):
    service, ctx = setup[0]()
    out = await service.check(ctx, "DELETE FROM mills")
    assert out.status == "rejected"
    assert (await run_row(db, out.run_id)).status == "rejected"


async def test_run_returns_rows_and_stores_the_result(db, setup):
    make, store = setup
    service, ctx = make()
    out = await service.run(ctx, "SELECT mill_code FROM mills ORDER BY mill_id")
    assert out.status == "ok"
    assert out.result.rows == [["M1"], ["M2"], ["M3"], ["M4"]]
    assert await store.get(out.result.result_id) == out.result
    row = await run_row(db, out.run_id)
    assert row.result_rows == [["M1"], ["M2"], ["M3"], ["M4"]]
    assert "LIMIT 1001" in row.final_sql
    assert await count_runs(db) == 1


async def test_check_rejects_an_unknown_column(setup):
    service, ctx = setup[0]()
    out = await service.check(ctx, "SELECT nope FROM mills")
    assert out.status == "rejected" and "nope" in out.reason


async def test_over_scan_limit_needs_approval_until_approved(db, setup):
    user = uuid.uuid4()
    service, ctx = setup[0](scan_limit=1_000, user_id=user)

    checked = await service.check(ctx, BIG)
    assert checked.status == "needs_approval" and checked.rows_scanned_estimate >= 100_000
    assert "request_go_ahead" in checked.reason

    blocked = await service.run(ctx, BIG)
    assert blocked.status == "needs_approval" and blocked.result is None

    approval_id = await service.record_approval(ctx, BIG, approved_by=user)
    assert (await service.check(ctx, BIG)).approved is True
    ran = await service.run(ctx, BIG)
    assert ran.status == "ok"
    assert len(ran.result.rows) == 1000 and ran.result.truncated is True
    row = await run_row(db, ran.run_id)
    assert row.approval_id == approval_id and row.status == "ok"
    assert await count_runs(db) == 4  # one row per call: check, run, check, run


async def test_approval_is_per_user(setup):
    service_a, ctx_a = setup[0](scan_limit=1_000)
    service_b, ctx_b = setup[0](scan_limit=1_000)
    await service_a.record_approval(ctx_a, BIG, approved_by=ctx_a.user_id)
    assert (await service_b.run(ctx_b, BIG)).status == "needs_approval"


async def test_slow_query_times_out(setup):
    service, ctx = setup[0](scan_limit=10**12, normal_timeout_s=1)
    out = await service.run(ctx, "SELECT COUNT(*) FROM coil_events a CROSS JOIN coil_events b")
    assert out.status == "timeout"
    assert out.reason == "The query ran longer than 1 seconds and was stopped. Try a narrower query."


# Beyond the plan's cases.

class SlowDispatcher:
    """Pretends an approved query took 2 seconds, so the speed rule applies on the small data."""

    async def run_approved(self, connection_id, final_sql):
        return build_result(["event_id"], [(1,)], False, 2.0)


async def test_rows_per_second_is_learned_from_a_slow_run(db, setup):
    service, ctx = setup[0](scan_limit=1_000, dispatcher=SlowDispatcher())
    await service.record_approval(ctx, BIG, approved_by=ctx.user_id)
    out = await service.run(ctx, BIG)
    assert out.status == "ok"
    speed = await db.scalar(select(Connection.rows_per_second).where(Connection.id == "plant_db"))
    expected = 0.8 * get_settings().default_rows_per_second + 0.2 * (out.rows_scanned_estimate / 2.0)
    assert speed == pytest.approx(expected)


async def test_fast_run_does_not_change_rows_per_second(db, setup):
    service, ctx = setup[0]()
    assert (await service.run(ctx, "SELECT mill_code FROM mills")).status == "ok"
    assert await db.scalar(select(Connection.rows_per_second).where(Connection.id == "plant_db")) is None


async def test_run_rejects_a_hidden_table_without_running_it(db, setup):
    make, _ = setup
    service, ctx = make()
    strict = AccessPolicy(frozenset({"mills"}), frozenset(), 5_000_000)
    ctx = QueryContext(ctx.user_id, ctx.role, ctx.connection, ctx.catalog, strict, None)
    out = await service.run(ctx, "SELECT coil_number FROM coils")
    assert out.status == "rejected" and out.result is None
    assert "coils" in out.reason
    assert (await run_row(db, out.run_id)).status == "rejected"


async def test_record_approval_refuses_sql_that_is_rejected(setup):
    from selectai.query.parse import QueryRejected

    service, ctx = setup[0]()
    with pytest.raises(QueryRejected):
        await service.record_approval(ctx, "DELETE FROM mills", approved_by=ctx.user_id)

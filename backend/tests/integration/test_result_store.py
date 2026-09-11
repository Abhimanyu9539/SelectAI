"""ResultStore against the real Redis and the test app database."""

import uuid
from datetime import date
from decimal import Decimal

import pytest
import redis.asyncio as aioredis

from selectai.appdb.models import QueryRun
from selectai.appdb.session import session_factory
from selectai.config import get_settings
from selectai.query.results import build_result
from selectai.query.store import ResultStore

pytestmark = pytest.mark.integration


@pytest.fixture
async def redis_client():
    client = aioredis.Redis.from_url(get_settings().redis_url)
    yield client
    await client.aclose()


@pytest.fixture
def result():
    return build_result(
        ["mill", "tonnes", "day", "planned", "note"],
        [("M1", Decimal("812.5"), date(2026, 12, 8), True, None), ("M2", 790, date(2026, 12, 9), False, 'a "b", c')],
        False, 0.42,
    )


@pytest.fixture
async def store(db, redis_client, result):
    yield ResultStore(redis_client, session_factory(db.bind), ttl_s=60)
    await redis_client.delete(f"result:{result.result_id}")


async def test_put_then_get(store, result):
    await store.put(result)
    assert await store.get(result.result_id) == result


async def test_redis_miss_loads_from_query_runs_and_refills_redis(db, store, redis_client, result):
    db.add(QueryRun(
        user_id=uuid.uuid4(), connection_id="plant_db", sql="SELECT 1", sql_hash="h", status="ok",
        result_id=uuid.UUID(result.result_id),
        result_columns=[c.model_dump() for c in result.columns], result_rows=result.rows,
        rows_returned=len(result.rows), truncated=result.truncated, duration_s=result.duration_s,
    ))
    await db.commit()
    key = f"result:{result.result_id}"
    assert await redis_client.exists(key) == 0

    assert await store.get(result.result_id) == result
    assert await redis_client.exists(key) == 1
    assert 0 < await redis_client.ttl(key) <= 60


async def test_unknown_id(store):
    assert await store.get(str(uuid.uuid4())) is None
    assert await store.get("not-a-uuid") is None

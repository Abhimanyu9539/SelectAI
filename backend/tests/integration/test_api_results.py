"""Results as JSON or CSV (only for the user who ran the query), and the connections a role can ask about."""

import csv
import io
import uuid
from datetime import date
from decimal import Decimal
from unittest.mock import ANY

import pytest
import redis.asyncio as aioredis
from sqlalchemy import delete, select, update

from selectai.appdb.models import ConnectionAccess, QueryRun, User
from selectai.appdb.session import session_factory
from selectai.config import get_settings
from selectai.query.results import build_result
from selectai.query.store import ResultStore
from tests.fixtures.api import ADMIN, OTHER, STAFF, login, sql_keys_in

pytestmark = pytest.mark.integration

EXPIRED = {"detail": "This result has expired. Ask the question again."}
PLANT_SUGGESTIONS = [
    "Which mill had the most downtime in the last 7 days?",
    "Show daily output against plan for the last 14 days",
    "What is our scrap this month?",
    "How many coil events were recorded in the last 30 days?",
]
QUALITY_SUGGESTIONS = [
    "How many coils were rejected at inspection last week, by mill?",
    "Show complaints by customer segment for the last 90 days",
    "How many rejects did we have last month?",
]


@pytest.fixture
async def redis_client():
    client = aioredis.Redis.from_url(get_settings().redis_url)
    yield client
    await client.aclose()


@pytest.fixture
async def stored(db, setup, redis_client):
    """The admin's result: Task 21's awkward row plus a date and a NULL, in Redis and in its query_runs row."""
    result = build_result(
        ["note", "missing", "flag", "amount", "day"],
        [('Mill 3, "north"\nline 2', None, True, Decimal("1.5"), date(2026, 12, 8))],
        False,
        0.1,
    )
    admin_id = await db.scalar(select(User.id).where(User.email == ADMIN))
    db.add(
        QueryRun(
            user_id=admin_id,
            connection_id="plant_db",
            sql="SELECT note FROM somewhere",
            final_sql="SELECT note FROM somewhere LIMIT 1001",
            sql_hash="h",
            status="ok",
            result_id=uuid.UUID(result.result_id),
            result_columns=[c.model_dump() for c in result.columns],
            result_rows=result.rows,
            rows_returned=1,
            truncated=False,
            duration_s=0.1,
        )
    )
    await db.commit()
    await ResultStore(redis_client, session_factory(db.bind), ttl_s=60).put(result)
    yield result
    await redis_client.delete(f"result:{result.result_id}")


async def test_csv_has_a_byte_order_mark_and_round_trips(api, stored):
    http = await api()
    await login(http, ADMIN)

    r = await http.get(f"/results/{stored.result_id}", params={"format": "csv"})

    assert r.status_code == 200
    assert r.headers["content-type"] == "text/csv; charset=utf-8"
    assert (
        r.headers["content-disposition"]
        == f'attachment; filename="selectai-{stored.result_id[:8]}.csv"'
    )
    assert r.content.startswith(b"\xef\xbb\xbf")
    rows = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"), newline="")))
    assert rows == [
        ["note", "missing", "flag", "amount", "day"],
        ['Mill 3, "north"\nline 2', "", "true", "1.5", "2026-12-08"],
    ]


async def test_json_has_the_result_and_no_sql(api, stored):
    http = await api()
    await login(http, ADMIN)

    default = await http.get(f"/results/{stored.result_id}")
    explicit = await http.get(f"/results/{stored.result_id}", params={"format": "json"})

    assert default.status_code == 200
    assert default.json() == explicit.json()
    assert default.json() == {
        "result_id": stored.result_id,
        "columns": [c.model_dump() for c in stored.columns],
        "rows": stored.rows,
        "truncated": False,
    }
    assert sql_keys_in(default.json()) == []
    assert "SELECT" not in default.text


async def test_another_users_result_is_404(api, stored):
    http = await api()
    await login(http, OTHER)

    for fmt in ("json", "csv"):
        r = await http.get(f"/results/{stored.result_id}", params={"format": fmt})
        assert r.status_code == 404
        assert r.json() == EXPIRED


async def test_a_result_gone_from_redis_comes_from_the_database(
    api, stored, redis_client
):
    http = await api()
    await login(http, ADMIN)
    await redis_client.delete(f"result:{stored.result_id}")

    r = await http.get(f"/results/{stored.result_id}")

    assert r.status_code == 200
    assert r.json()["rows"] == stored.rows


async def test_a_result_gone_from_redis_and_the_database_has_expired(
    api, db, stored, redis_client
):
    http = await api()
    await login(http, ADMIN)
    await redis_client.delete(f"result:{stored.result_id}")
    await db.execute(
        delete(QueryRun).where(QueryRun.result_id == uuid.UUID(stored.result_id))
    )
    await db.commit()

    r = await http.get(f"/results/{stored.result_id}")

    assert r.status_code == 404
    assert r.json() == EXPIRED


async def test_an_unknown_result_has_expired_and_a_bad_format_is_422(api, stored):
    http = await api()
    await login(http, ADMIN)

    unknown = await http.get(f"/results/{uuid.uuid4()}")
    bad_format = await http.get(
        f"/results/{stored.result_id}", params={"format": "xml"}
    )

    assert (unknown.status_code, unknown.json()) == (404, EXPIRED)
    assert bad_format.status_code == 422


async def test_connections_list_both_with_suggestions(api, setup):
    http = await api()
    await login(http, ADMIN)

    r = await http.get("/connections")

    assert r.status_code == 200
    assert r.json() == [
        {
            "id": "plant_db",
            "name": "PLANT_DB",
            "engine": "postgresql",
            "status": "ok",
            "table_count": 10,
            "suggestions": PLANT_SUGGESTIONS,
            "last_synced_at": ANY,
            "rows_per_second": None,
        },
        {
            "id": "quality_db",
            "name": "QUALITY_DB",
            "engine": "postgresql",
            "status": "ok",
            "table_count": 0,  # setup syncs PLANT_DB only
            "suggestions": QUALITY_SUGGESTIONS,
            "last_synced_at": None,
            "rows_per_second": None,
        },
    ]


async def test_connections_follow_the_roles_policy(api, db, setup):
    await db.execute(
        delete(ConnectionAccess).where(
            ConnectionAccess.role == "staff",
            ConnectionAccess.connection_id == "quality_db",
        )
    )
    await db.execute(
        update(ConnectionAccess)
        .where(
            ConnectionAccess.role == "staff",
            ConnectionAccess.connection_id == "plant_db",
        )
        .values(allowed_tables=["mills", "shifts", "daily_production"])
    )
    await db.commit()
    http = await api()
    await login(http, STAFF)

    r = await http.get("/connections")

    assert [(c["id"], c["table_count"]) for c in r.json()] == [("plant_db", 3)]


async def test_results_and_connections_need_a_signed_in_user(api, stored):
    http = await api()

    assert (await http.get(f"/results/{stored.result_id}")).status_code == 401
    assert (await http.get("/connections")).status_code == 401

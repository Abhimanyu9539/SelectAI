import uuid

import pytest
from sqlalchemy import func, select

from selectai.appdb.models import Connection, ConnectionAccess
from selectai.config import get_settings
from selectai.connections.registry import (
    AccessIn,
    UnknownConnection,
    get_connection,
    get_policy,
    get_target_url,
    list_connections,
    seed_connections,
    set_scan_limit,
    upsert_access,
)

pytestmark = pytest.mark.integration


async def count(db, model) -> int:
    return await db.scalar(select(func.count()).select_from(model))


async def test_seed_twice_gives_two_connections_and_four_access_rows(db):
    await seed_connections(db, get_settings())
    await seed_connections(db, get_settings())
    assert await count(db, Connection) == 2
    assert await count(db, ConnectionAccess) == 4


async def test_seeding_again_keeps_the_access_an_admin_set(db):
    await seed_connections(db, get_settings())
    rule = {"allowed_tables": ["mills"], "denied_columns": ["mills.name"], "scan_limit": 50_000}
    await upsert_access(db, AccessIn(connection_id="plant_db", role="staff", **rule))
    await seed_connections(db, get_settings())  # every backend container does this when it starts
    policy = await get_policy(db, uuid.uuid4(), "staff", "plant_db")
    assert policy.allowed_tables == frozenset({"mills"})
    assert policy.denied_columns == frozenset({"mills.name"})
    assert policy.scan_limit == 50_000


async def test_staff_policy_on_plant_db_is_open(db):
    await seed_connections(db, get_settings())
    policy = await get_policy(db, uuid.uuid4(), "staff", "plant_db")
    assert policy.allowed_tables is None
    assert policy.denied_columns == frozenset()
    assert policy.scan_limit == 5_000_000


async def test_connections_and_read_only_urls(db):
    settings = get_settings()
    await seed_connections(db, settings)
    assert [c.id for c in await list_connections(db)] == ["plant_db", "quality_db"]
    plant = await get_connection(db, "plant_db")
    assert (plant.name, plant.engine, plant.dialect) == ("PLANT_DB", "postgresql", "postgres")
    key = settings.fernet_key.get_secret_value()
    assert await get_target_url(db, "plant_db", key) == settings.plant_db_ro_url
    assert await get_target_url(db, "quality_db", key) == settings.quality_db_ro_url


async def test_unknown_connection_raises(db):
    await seed_connections(db, get_settings())
    with pytest.raises(UnknownConnection):
        await get_connection(db, "sales_db")
    with pytest.raises(UnknownConnection):
        await get_policy(db, uuid.uuid4(), "staff", "sales_db")


async def test_set_scan_limit(db):
    await seed_connections(db, get_settings())
    await set_scan_limit(db, "admin", "plant_db", 50_000)
    assert (await get_policy(db, uuid.uuid4(), "admin", "plant_db")).scan_limit == 50_000
    assert (await get_policy(db, uuid.uuid4(), "staff", "plant_db")).scan_limit == 5_000_000
    with pytest.raises(UnknownConnection):
        await set_scan_limit(db, "admin", "sales_db", 50_000)

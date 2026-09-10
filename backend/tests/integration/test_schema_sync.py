"""Needs PLANT_DB and QUALITY_DB from the small build (Task 10): python -m selectai.synth build --profile small."""

import pytest
from sqlalchemy import func, select

from selectai.appdb.models import SchemaColumn, SchemaTable
from selectai.catalog.sync import sync_schema
from selectai.config import get_settings
from selectai.connections.registry import seed_connections

pytestmark = pytest.mark.integration


@pytest.fixture
async def synced(db):
    """Sync both databases through their read-only logins; return the table counts sync_schema reported."""
    s = get_settings()
    await seed_connections(db, s)
    return {
        "plant_db": await sync_schema(db, "plant_db", s.plant_db_ro_url),
        "quality_db": await sync_schema(db, "quality_db", s.quality_db_ro_url),
    }


async def get_table(db, connection_id: str, name: str) -> SchemaTable:
    return await db.scalar(
        select(SchemaTable).where(SchemaTable.connection_id == connection_id, SchemaTable.name == name)
    )


async def get_column(db, connection_id: str, table: str, name: str) -> SchemaColumn:
    return await db.scalar(
        select(SchemaColumn)
        .join(SchemaTable, SchemaColumn.table_id == SchemaTable.id)
        .where(SchemaTable.connection_id == connection_id, SchemaTable.name == table, SchemaColumn.name == name)
    )


async def count_tables(db, connection_id: str) -> int:
    return await db.scalar(select(func.count()).where(SchemaTable.connection_id == connection_id))


async def test_table_counts(db, synced):
    assert synced == {"plant_db": 10, "quality_db": 8}
    assert await count_tables(db, "plant_db") == 10
    assert await count_tables(db, "quality_db") == 8


async def test_coils_row_count_estimate(db, synced):
    coils = await get_table(db, "plant_db", "coils")
    assert 15_000 <= coils.row_count_estimate <= 20_000


async def test_descriptions(db, synced):
    assert (await get_table(db, "plant_db", "coils")).description
    assert "tonnes" in (await get_column(db, "plant_db", "coils", "weight_t")).description
    assert (await get_column(db, "quality_db", "inspections", "result")).description


async def test_keys(db, synced):
    coil_id = await get_column(db, "plant_db", "coil_events", "coil_id")
    assert coil_id.references == "coils.coil_id"
    assert not coil_id.is_primary_key

    mill_id = await get_column(db, "plant_db", "mills", "mill_id")
    assert mill_id.is_primary_key
    assert mill_id.references is None
    assert (mill_id.data_type, mill_id.ordinal) == ("integer", 1)


async def test_sync_again_replaces_rows(db, synced):
    columns = await db.scalar(select(func.count()).select_from(SchemaColumn))
    assert await sync_schema(db, "plant_db", get_settings().plant_db_ro_url) == 10
    assert await count_tables(db, "plant_db") == 10
    assert await db.scalar(select(func.count()).select_from(SchemaColumn)) == columns

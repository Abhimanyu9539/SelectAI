"""Needs PLANT_DB from the small build (Task 10): python -m selectai.synth build --profile small."""

import pytest
from sqlalchemy import func, select

from selectai.appdb.models import GlossaryTerm
from selectai.catalog.catalog import load_catalog
from selectai.catalog.glossary import seed_glossary
from selectai.catalog.sync import sync_schema
from selectai.config import get_settings
from selectai.connections.registry import AccessPolicy, seed_connections

pytestmark = pytest.mark.integration


async def test_seed_glossary_twice_gives_five_rows(db):
    await seed_connections(db, get_settings())
    assert await seed_glossary(db) == 5
    assert await seed_glossary(db) == 5
    assert await db.scalar(select(func.count()).select_from(GlossaryTerm)) == 5  # 2 + 1 + 2, not 10


async def test_load_catalog(db):
    s = get_settings()
    await seed_connections(db, s)
    await sync_schema(db, "plant_db", s.plant_db_ro_url)
    await seed_glossary(db)

    cat = await load_catalog(db, "plant_db", AccessPolicy(None, frozenset(), 5_000_000))
    assert cat.connection.name == "PLANT_DB"
    assert len(cat.tables) == 10
    coils = next(t for t in cat.tables if t.name == "coils")
    assert 15_000 <= coils.row_count_estimate <= 20_000
    assert [c.name for c in coils.columns][:2] == ["coil_id", "coil_number"]  # in column order
    assert [(e.term, [m.label for m in e.meanings]) for e in cat.glossary] == [
        ("scrap", ["Coil scrap by weight", "Rejected slabs by count"]),
        ("output", ["Actual tonnes produced"]),
    ]

    strict = AccessPolicy(frozenset({"coils", "mills"}), frozenset({"coils.weight_t"}), 5_000_000)
    cat = await load_catalog(db, "plant_db", strict)
    assert sorted(t.name for t in cat.tables) == ["coils", "mills"]
    assert "weight_t" not in [c.name for c in next(t for t in cat.tables if t.name == "coils").columns]

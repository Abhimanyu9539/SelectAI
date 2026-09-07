import pytest
from selectai.synth.descriptions import SCHEMA_DIR, ddl_tables, load_descriptions

CASES = [("plant_db", 10), ("quality_db", 8)]

@pytest.mark.parametrize("db,count", CASES)
def test_every_table_and_column_is_described(db, count):
    tables = ddl_tables(SCHEMA_DIR / f"{db}.sql")
    desc = load_descriptions(SCHEMA_DIR / f"{db}.yaml")
    assert len(tables) == count
    assert set(tables) == set(desc)
    for t, cols in tables.items():
        assert set(cols) == set(desc[t].columns), t
        assert desc[t].description.strip()
        assert all(v.strip() for v in desc[t].columns.values())

def test_scrap_descriptions_name_their_units():
    d = load_descriptions(SCHEMA_DIR / "plant_db.yaml")
    assert "tonnes" in d["coil_scrap"].columns["scrap_weight_t"]
    assert "count" in d["slab_rejections"].description.lower()

def test_rejects_descriptions():
    d = load_descriptions(SCHEMA_DIR / "quality_db.yaml")
    assert "reject" in d["inspections"].columns["result"]
    assert "spec" in d["test_results"].columns["within_spec"]

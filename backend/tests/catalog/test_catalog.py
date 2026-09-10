from dataclasses import replace

from selectai.catalog.catalog import filter_catalog, render_catalog_text, render_glossary_text
from selectai.connections.registry import AccessPolicy
from tests.fixtures.catalog import catalog_from_files

OPEN = AccessPolicy(None, frozenset(), 5_000_000)


def table(cat, name):
    return next(t for t in cat.tables if t.name == name)


def column(cat, table_name, name):
    return next(c for c in table(cat, table_name).columns if c.name == name)


def test_catalog_from_files():
    plant = catalog_from_files("plant_db")
    assert plant.connection.name == "PLANT_DB"
    assert len(plant.tables) == 10
    assert len(catalog_from_files("quality_db").tables) == 8
    assert column(plant, "mills", "mill_id").is_primary_key
    assert column(plant, "coil_events", "coil_id").references == "coils.coil_id"
    assert "tonnes" in column(plant, "coils", "weight_t").description
    assert [e.term for e in plant.glossary] == ["scrap", "output"]


def test_render_catalog_text_is_stable_and_sorted():
    cat = catalog_from_files("plant_db")
    text = render_catalog_text(cat)
    assert render_catalog_text(cat) == text
    lines = text.splitlines()
    assert len(lines) == 10
    assert lines == sorted(lines)
    assert f"- coils (~0 rows): {table(cat, 'coils').description}" in lines


def test_render_catalog_text_row_counts():
    cat = catalog_from_files("plant_db")
    coils = replace(table(cat, "coils"), row_count_estimate=17_280)
    text = render_catalog_text(replace(cat, tables=[coils]))
    assert text == f"- coils (~17,280 rows): {coils.description}"


def test_render_glossary_text():
    lines = render_glossary_text(catalog_from_files("plant_db")).splitlines()
    assert lines == [
        '- "output": 1) Actual tonnes produced (daily_production, production_plan)',
        '- "scrap": 1) Coil scrap by weight (coil_scrap); 2) Rejected slabs by count (slab_rejections)',
    ]


def test_filter_catalog_open_policy_keeps_everything():
    cat = catalog_from_files("plant_db")
    assert filter_catalog(cat, OPEN) == cat


def test_filter_catalog_drops_denied_column():
    cat = catalog_from_files("plant_db")
    filtered = filter_catalog(cat, AccessPolicy(None, frozenset({"coils.weight_t"}), 5_000_000))
    assert "weight_t" not in [c.name for c in table(filtered, "coils").columns]
    assert "thickness_mm" in [c.name for c in table(filtered, "coils").columns]
    assert "weight_t" in [c.name for c in table(cat, "coils").columns]  # the input is not changed


def test_filter_catalog_hides_tables_outside_the_allow_list():
    cat = catalog_from_files("plant_db")
    filtered = filter_catalog(cat, AccessPolicy(frozenset({"coils", "mills"}), frozenset(), 5_000_000))
    assert sorted(t.name for t in filtered.tables) == ["coils", "mills"]
    # Nothing left points at a hidden table: references to it are cleared and glossary meanings
    # that use it are dropped (here every meaning, so no terms are left).
    assert column(filtered, "coils", "mill_id").references == "mills.mill_id"
    assert column(filtered, "coils", "shift_id").references is None
    assert filtered.glossary == []


def test_filter_catalog_drops_glossary_meanings_that_use_a_hidden_table_or_denied_column():
    cat = catalog_from_files("plant_db")
    no_slabs = AccessPolicy(frozenset(t.name for t in cat.tables) - {"slab_rejections"}, frozenset(), 5_000_000)
    scrap = next(e for e in filter_catalog(cat, no_slabs).glossary if e.term == "scrap")
    assert [m.label for m in scrap.meanings] == ["Coil scrap by weight"]

    no_scrap_weight = AccessPolicy(None, frozenset({"coil_scrap.scrap_weight_t"}), 5_000_000)
    scrap = next(e for e in filter_catalog(cat, no_scrap_weight).glossary if e.term == "scrap")
    assert [m.label for m in scrap.meanings] == ["Rejected slabs by count"]

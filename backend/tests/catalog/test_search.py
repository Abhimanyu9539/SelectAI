from selectai.catalog.search import search_schema, tokens
from tests.fixtures.catalog import catalog_from_files


def match(result, name):
    return next(t for t in result.tables if t.name == name)


def test_tokens():
    assert tokens("Coil_Events, IDs of a mill") == {"coil", "event", "id", "mill"}


def test_scrap_finds_the_glossary_term_and_coil_scrap():
    result = search_schema(catalog_from_files("plant_db"), ["scrap"])
    assert [e.term for e in result.glossary] == ["scrap"]
    assert len(result.glossary[0].meanings) == 2
    coil_scrap = match(result, "coil_scrap")
    assert coil_scrap.strength == "strong"
    assert coil_scrap.matched_columns == ["scrap_id", "scrap_date", "scrap_weight_t"]
    assert result.tables[0].name == "coil_scrap"


def test_downtime_and_mill_rank_their_tables_first():
    result = search_schema(catalog_from_files("plant_db"), ["downtime", "mill"])
    assert {t.name for t in result.tables[:2]} == {"downtime_events", "mills"}


def test_description_only_match_is_partial():
    # "rated" is only in the mills description ("...with its rated capacity...").
    result = search_schema(catalog_from_files("plant_db"), ["rated"])
    assert [(t.name, t.strength, t.matched_columns) for t in result.tables] == [("mills", "partial", [])]


def test_glossary_term_matches_on_its_token():
    result = search_schema(catalog_from_files("quality_db"), ["reject"])
    assert [e.term for e in result.glossary] == ["rejects"]


def test_no_match():
    result = search_schema(catalog_from_files("plant_db"), ["payroll"])
    assert result.tables == []
    assert result.glossary == []


def test_at_most_ten_tables():
    cat = catalog_from_files("plant_db")
    cat.tables.extend(cat.tables[:5])  # 15 tables, most of them with a mill_id column
    assert len(search_schema(cat, ["mill"]).tables) == 10

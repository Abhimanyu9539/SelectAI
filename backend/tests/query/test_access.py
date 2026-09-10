import pytest

from selectai.catalog.catalog import filter_catalog
from selectai.connections.registry import AccessPolicy
from selectai.query.access import check_access
from selectai.query.parse import QueryRejected, validate_select
from tests.fixtures.catalog import catalog_from_files

OPEN = AccessPolicy(None, frozenset(), 5_000_000)
STRICT = AccessPolicy(frozenset({"coils", "mills"}), frozenset({"coils.weight_t"}), 5_000_000)


@pytest.fixture(scope="module")
def cat():
    return catalog_from_files("plant_db")


def check(sql, catalog, policy):
    check_access(validate_select(sql, "postgres"), catalog, policy)


def rejected_code(sql, catalog, policy):
    with pytest.raises(QueryRejected) as e:
        check(sql, catalog, policy)
    return e.value.code


def test_open_policy_unknown_table(cat):
    assert rejected_code("SELECT * FROM payroll", cat, OPEN) == "unknown_table"


def test_open_policy_known_table_passes(cat):
    check("SELECT coil_number FROM coils", cat, OPEN)


@pytest.mark.parametrize("sql,code", [
    ("SELECT * FROM downtime_events", "unknown_table"),
    ("SELECT weight_t FROM coils", "denied_column"),
    ("SELECT c.weight_t FROM coils AS c", "denied_column"),
    ("SELECT * FROM coils", "select_star_denied"),
])
def test_strict_policy_rejects(cat, sql, code):
    assert rejected_code(sql, filter_catalog(cat, STRICT), STRICT) == code


def test_strict_policy_join_passes(cat):
    sql = "SELECT c.coil_number, m.name FROM coils c JOIN mills m ON m.mill_id = c.mill_id"
    check(sql, filter_catalog(cat, STRICT), STRICT)


# Beyond the plan's cases.

def test_hidden_table_message_does_not_reveal_it(cat):
    with pytest.raises(QueryRejected) as e:
        check("SELECT * FROM downtime_events", filter_catalog(cat, STRICT), STRICT)
    assert e.value.message == "Table 'downtime_events' isn't available on this connection. Use search_schema to find the right table."


@pytest.mark.parametrize("sql", [
    "SELECT c FROM coils c",
    "SELECT (c).weight_t FROM coils c",
    "SELECT to_json(coils) FROM coils",
])
def test_whole_row_reference_to_table_with_denied_column(cat, sql):
    # Postgres reads a bare table name or alias as the whole row, denied columns included.
    assert rejected_code(sql, filter_catalog(cat, STRICT), STRICT) == "denied_column"


def test_count_star_passes_with_denied_column(cat):
    check("SELECT COUNT(*) FROM coils", filter_catalog(cat, STRICT), STRICT)


def test_table_in_other_schema_is_unknown(cat):
    assert rejected_code("SELECT coil_number FROM other.coils", cat, OPEN) == "unknown_table"
    check("SELECT coil_number FROM public.coils", cat, OPEN)

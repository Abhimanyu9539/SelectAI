"""Scan estimates through the read-only logins (which also proves EXPLAIN works for selectai_ro). Needs the small build (Task 10)."""

import time

import pytest
from sqlalchemy import create_engine

from selectai.config import get_settings
from selectai.query.estimate import estimate_rows_scanned

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def conns():
    s = get_settings()
    engines = {"plant_db": create_engine(s.plant_db_ro_url), "quality_db": create_engine(s.quality_db_ro_url)}
    with engines["plant_db"].connect() as plant, engines["quality_db"].connect() as quality:
        yield {"plant_db": plant, "quality_db": quality}
    for engine in engines.values():
        engine.dispose()


def count(conn, table):
    return conn.exec_driver_sql(f"SELECT COUNT(*) FROM {table}").scalar()


@pytest.mark.parametrize("db,table,sql", [
    ("plant_db", "coil_events", "SELECT * FROM coil_events WHERE event_time >= '2026-12-01'"),  # no index on event_time
    ("quality_db", "inspections", "SELECT * FROM inspections WHERE inspection_date >= '2026-12-01'"),
])
def test_filter_without_index_counts_the_whole_table(conns, db, table, sql):
    assert estimate_rows_scanned(conns[db], sql) >= 0.9 * count(conns[db], table)


@pytest.mark.parametrize("db,sql", [
    ("plant_db", "SELECT * FROM mills WHERE mill_id = 3"),
    ("quality_db", "SELECT * FROM inspections WHERE inspection_id = 5"),
])
def test_lookup_by_key_is_small(conns, db, sql):
    assert estimate_rows_scanned(conns[db], sql) <= 10


def test_percent_sign_in_sql(conns):
    # psycopg reads a bare % as a placeholder unless it is doubled.
    assert estimate_rows_scanned(conns["plant_db"], "SELECT name FROM mills WHERE name LIKE 'Mill%' AND 10 % 3 = 1") == 4


def test_huge_query_is_estimated_not_run(conns):
    start = time.monotonic()
    rows = estimate_rows_scanned(conns["plant_db"], "SELECT COUNT(*) FROM coil_events a CROSS JOIN coil_events b")
    assert time.monotonic() - start < 5
    assert rows > 0

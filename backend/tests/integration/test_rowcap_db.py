"""Runs capped SQL through the read-only logins. Needs the small build (Task 10)."""

import pytest
from sqlalchemy import create_engine

from selectai.config import get_settings
from selectai.query.parse import validate_select
from selectai.query.rowcap import apply_row_cap

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def run():
    s = get_settings()
    engines = {"plant_db": create_engine(s.plant_db_ro_url), "quality_db": create_engine(s.quality_db_ro_url)}

    def run(db: str, sql: str, cap: bool = True) -> list:
        if cap:
            sql = apply_row_cap(validate_select(sql, "postgres"), 1001)
        with engines[db].connect() as conn:
            return [row[0] for row in conn.exec_driver_sql(sql)]

    yield run
    for engine in engines.values():
        engine.dispose()


@pytest.mark.parametrize("db,sql,count", [
    ("plant_db", "SELECT event_id FROM coil_events", 1001),
    ("plant_db", "SELECT event_id FROM coil_events ORDER BY event_id LIMIT 5", 5),
    ("plant_db", "SELECT event_id FROM coil_events LIMIT 5000", 1001),
    ("plant_db", "SELECT coil_id FROM coils UNION SELECT coil_id FROM coil_scrap", 1001),
    ("quality_db", "SELECT inspection_id FROM inspections", 1001),
    ("quality_db", "SELECT coil_number FROM inspections UNION SELECT coil_number FROM dispatches ORDER BY 1", 1001),
    # Beyond the plan's cases: the wrapped form runs, and WITH TIES keeps its ties (all of mill 1's coils).
    ("plant_db", "SELECT event_id FROM coil_events LIMIT ALL", 1001),
    ("plant_db", "SELECT mill_id FROM coils ORDER BY mill_id FETCH FIRST 3 ROWS WITH TIES", 1001),
])
def test_row_count(run, db, sql, count):
    assert len(run(db, sql)) == count


def test_offset_starts_after_the_skipped_rows(run):
    rows = run("plant_db", "SELECT event_id FROM coil_events ORDER BY event_id OFFSET 10")
    eleventh = run("plant_db", "SELECT event_id FROM coil_events ORDER BY event_id LIMIT 1 OFFSET 10", cap=False)
    assert len(rows) == 1001 and rows[0] == eleventh[0]


def test_union_all_with_order_by_stays_sorted(run):
    rows = run("plant_db", "SELECT coil_id FROM coils UNION ALL SELECT coil_id FROM coil_scrap ORDER BY 1")
    assert len(rows) == 1001 and rows == sorted(rows)


def test_cte_with_order_by_desc_starts_at_the_maximum(run):
    rows = run("plant_db", "WITH x AS (SELECT coil_id FROM coils) SELECT coil_id FROM x ORDER BY coil_id DESC")
    maximum = run("plant_db", "SELECT MAX(coil_id) FROM coils", cap=False)
    assert len(rows) == 1001 and rows[0] == maximum[0]

import json
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from selectai.config import get_settings
from selectai.synth.__main__ import main

pytestmark = pytest.mark.integration

COLUMN_DESCRIPTION = """
    SELECT col_description(a.attrelid, a.attnum) FROM pg_attribute a
    WHERE a.attrelid = '{table}'::regclass AND a.attname = '{column}'
"""


@pytest.fixture(scope="module")
def counts():
    """Run the small build once; return the CSV row counts it wrote to build.json."""
    main(["build", "--profile", "small", "--recreate"])
    build_json = Path(get_settings().generated_dir) / "small" / "build.json"
    return json.loads(build_json.read_text(encoding="utf-8"))["counts"]


def scalar(url: str, sql: str):
    engine = create_engine(url)
    try:
        with engine.connect() as conn:
            return conn.execute(text(sql)).scalar_one()
    finally:
        engine.dispose()


def test_read_only_counts_equal_csv_counts(counts):
    s = get_settings()
    ro_urls = {"plant_db": s.plant_db_ro_url, "quality_db": s.quality_db_ro_url}
    assert len(counts) == 18
    for key, expected in counts.items():
        db, table = key.split(".")
        assert scalar(ro_urls[db], f"SELECT count(*) FROM {table}") == expected, key


def test_column_descriptions(counts):
    s = get_settings()
    assert "tonnes" in scalar(s.plant_db_ro_url, COLUMN_DESCRIPTION.format(table="coils", column="weight_t"))
    assert scalar(s.quality_db_ro_url, COLUMN_DESCRIPTION.format(table="inspections", column="result"))


@pytest.mark.parametrize("url_name,sql", [
    ("plant_db_ro_url", "INSERT INTO mills VALUES (9, 'M9', 'Mill 9', 'hot strip', 1000)"),
    ("quality_db_ro_url", "INSERT INTO customers VALUES (999, 'Test Customer', 'Germany', 'energy')"),
])
def test_read_only_login_cannot_write(counts, url_name, sql):
    engine = create_engine(getattr(get_settings(), url_name))
    try:
        with engine.connect() as conn:
            with pytest.raises(DBAPIError):
                conn.execute(text(sql))
                conn.commit()
    finally:
        engine.dispose()


def test_analyze_ran(counts):
    sql = "SELECT reltuples FROM pg_class WHERE relname = 'inspections'"
    assert scalar(get_settings().quality_db_ro_url, sql) > 0

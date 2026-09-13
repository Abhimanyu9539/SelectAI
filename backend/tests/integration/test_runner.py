"""run_select through the read-only logins. Needs the small build (Task 10)."""

import pytest

from selectai.config import get_settings
from selectai.query.runner import QueryFailed, QueryTimeout, run_select

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def urls():
    s = get_settings()
    return {"plant_db": s.plant_db_ro_url, "quality_db": s.quality_db_ro_url}


def test_more_rows_than_max_is_truncated(urls):
    r = run_select(urls["plant_db"], "SELECT event_id FROM coil_events", 30, 1000)
    assert len(r.rows) == 1000 and r.truncated is True
    assert r.columns == ["event_id"]


def test_fewer_rows_than_max_is_not_truncated(urls):
    r = run_select(urls["quality_db"], "SELECT customer_id FROM customers", 30, 1000)
    assert len(r.rows) == 40 and r.truncated is False
    assert r.duration_s >= 0


def test_slow_query_times_out(urls):
    with pytest.raises(QueryTimeout):
        run_select(urls["plant_db"], "SELECT pg_sleep(5)", 1, 1000)


def test_database_error_is_query_failed_without_connection_details(urls):
    with pytest.raises(QueryFailed) as e:
        run_select(urls["plant_db"], "SELECT nope FROM mills", 30, 1000)
    assert "nope" in str(e.value) and "://" not in str(e.value)


# Beyond the plan's cases.

def test_percent_signs_reach_the_database_unchanged(urls):
    # psycopg reads a bare % as a placeholder: LIKE 'Mill%' would fail and '%s' would come back as '$1'.
    r = run_select(urls["plant_db"], "SELECT name, 10 % 3 AS m, '%s' AS s FROM mills WHERE name LIKE 'Mill%' ORDER BY name", 30, 1000)
    assert r.rows[0] == ("Mill 1", 1, "%s") and len(r.rows) == 4


def test_runs_read_only_even_on_a_login_that_can_write():
    # selectai_ro is read-only by default, so use the admin login to see the runner's own SET TRANSACTION READ ONLY.
    r = run_select(get_settings().plant_db_admin_url, "SELECT current_setting('transaction_read_only')", 30, 1000)
    assert r.rows == [("on",)]


def test_unreachable_database_message_has_no_connection_details():
    url = "postgresql+psycopg://selectai_ro:s3cret-pw@127.0.0.1:1/plant_db"
    with pytest.raises(QueryFailed) as e:
        run_select(url, "SELECT 1", 30, 1000)
    message = str(e.value)
    assert "127.0.0.1" not in message and "s3cret-pw" not in message and "selectai_ro" not in message


def test_query_works_after_the_database_drops_pooled_connections(urls):
    """After a restart or rebuild of the target, the first query must not fail on a dead pooled connection."""
    from sqlalchemy import create_engine, text

    run_select(urls["plant_db"], "SELECT 1", 30, 10)  # leaves a connection in the pool
    admin = create_engine(get_settings().plant_db_admin_url)
    try:
        with admin.begin() as conn:
            conn.execute(text("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE usename = 'selectai_ro'"))
    finally:
        admin.dispose()
    assert run_select(urls["plant_db"], "SELECT 1", 30, 10).rows == [(1,)]

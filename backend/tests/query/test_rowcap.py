import pytest

from selectai.query.parse import validate_select
from selectai.query.rowcap import apply_row_cap


def capped(sql):
    return apply_row_cap(validate_select(sql, "postgres"), 1001)


def test_no_limit_gets_the_cap():
    assert capped("SELECT name FROM customers").endswith("LIMIT 1001")


def test_smaller_limit_stays():
    assert capped("SELECT name FROM customers LIMIT 5").endswith("LIMIT 5")


def test_larger_limit_is_lowered():
    assert capped("SELECT name FROM customers LIMIT 5000").endswith("LIMIT 1001")


def test_set_operation_with_order_by_gets_the_cap():
    assert capped("SELECT name FROM customers UNION SELECT destination FROM dispatches ORDER BY 1").endswith("LIMIT 1001")


# Beyond the plan's cases.

def test_fetch_first_counts_as_a_limit():
    assert capped("SELECT name FROM customers FETCH FIRST 5 ROWS ONLY").endswith("LIMIT 5")


@pytest.mark.parametrize("sql", [
    "SELECT name FROM customers LIMIT ALL",
    "SELECT name FROM customers LIMIT (SELECT 5)",
    # LIMIT 5 would drop the rows tied with the fifth.
    "SELECT name FROM customers ORDER BY country FETCH FIRST 5 ROWS WITH TIES",
])
def test_limit_that_is_not_a_whole_number_is_wrapped(sql):
    out = capped(sql)
    assert out.startswith("SELECT * FROM (") and out.endswith(") AS capped LIMIT 1001")


def test_parsed_query_is_not_changed():
    parsed = validate_select("SELECT name FROM customers LIMIT 5000", "postgres")
    apply_row_cap(parsed, 1001)
    assert parsed.expression.sql(dialect="postgres") == "SELECT name FROM customers LIMIT 5000"

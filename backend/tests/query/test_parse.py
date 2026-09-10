import pytest
from selectai.query.parse import QueryRejected, validate_select

REJECT = [
    ("postgres", "DELETE FROM mills", "not_select"),
    ("postgres", "UPDATE mills SET name = 'x'", "not_select"),
    ("postgres", "SELECT 1; SELECT 2", "multiple_statements"),
    ("postgres", "SELECT 1; DROP TABLE mills", "multiple_statements"),
    ("postgres", "SELECT * INTO mills_copy FROM mills", "select_into"),
    ("postgres", "SELECT * FROM mills FOR SHARE", "locking"),
    ("postgres", "DO $$ BEGIN DELETE FROM mills; END $$", None),
    ("postgres", "SELECT * FROM dblink('host=x', 'SELECT 1') AS t", "forbidden_function"),
    ("postgres", "WITH d AS (DELETE FROM customers RETURNING *) SELECT * FROM d", "writes_data"),
    ("postgres", "SELECT * FROM customers FOR UPDATE", "locking"),
    ("postgres", "SELECT pg_sleep(10)", "forbidden_function"),
    ("postgres", "SELECT pg_read_file('/etc/passwd')", "forbidden_function"),
    ("postgres", "COPY customers TO '/tmp/x'", None),
    ("postgres", "", None),
]


@pytest.mark.parametrize("dialect,sql,code", REJECT)
def test_rejected(dialect, sql, code):
    with pytest.raises(QueryRejected) as e:
        validate_select(sql, dialect)
    if code:
        assert e.value.code == code


ALLOW = [
    ("postgres", "SELECT mill_code FROM public.mills ORDER BY mill_id LIMIT 10", {"mills"}),
    ("postgres", "WITH d AS (SELECT mill_id, SUM(duration_min) AS m FROM downtime_events GROUP BY mill_id) SELECT * FROM d", {"downtime_events"}),
    ("postgres", "SELECT name FROM customers UNION SELECT destination FROM dispatches", {"customers", "dispatches"}),
    ("postgres", "SELECT customer_id, RANK() OVER (ORDER BY customer_id) FROM customers LIMIT 5", {"customers"}),
    ("postgres", "SELECT 1 AS x -- ; DROP TABLE mills", set()),
]


@pytest.mark.parametrize("dialect,sql,tables", ALLOW)
def test_allowed(dialect, sql, tables):
    assert validate_select(sql, dialect).tables == frozenset(tables)


def test_cte_named_like_a_table_still_counts_the_table():
    # Inside the CTE body, payroll is the real table, so Task 17's allow-list must see it.
    sql = "WITH payroll AS (SELECT * FROM payroll) SELECT * FROM payroll"
    assert validate_select(sql, "postgres").tables == frozenset({"payroll"})


def test_unterminated_string_is_a_parse_error():
    with pytest.raises(QueryRejected) as e:
        validate_select("SELECT 'abc", "postgres")
    assert e.value.code == "parse_error"


@pytest.mark.parametrize("sql", [
    "SELECT table_to_xml('downtime_events', true, false, '')",
    "SELECT table_to_xmlschema('downtime_events', true, false, '')",
    "SELECT table_to_xml_and_xmlschema('downtime_events', true, false, '')",
    "SELECT query_to_xml('SELECT * FROM downtime_events', true, false, '')",
    "SELECT query_to_xmlschema('SELECT * FROM downtime_events', true, false, '')",
    "SELECT query_to_xml_and_xmlschema('SELECT * FROM downtime_events', true, false, '')",
    "SELECT cursor_to_xml('c', 10, true, false, '')",
    "SELECT cursor_to_xmlschema('c', true, false, '')",
    "SELECT schema_to_xml('public', true, false, '')",
    "SELECT schema_to_xmlschema('public', true, false, '')",
    "SELECT schema_to_xml_and_xmlschema('public', true, false, '')",
    "SELECT database_to_xml(true, false, '')",
    "SELECT database_to_xmlschema(true, false, '')",
    "SELECT database_to_xml_and_xmlschema(true, false, '')",
    "SELECT * FROM ts_stat('SELECT to_tsvector(reason) FROM downtime_events')",
])
def test_functions_that_read_tables_by_name_or_sql_string(sql):
    # These read a table named in a string, or run SQL given as a string, so the
    # table never appears in the parsed query and would slip past Task 17's allow-list.
    with pytest.raises(QueryRejected) as e:
        validate_select(sql, "postgres")
    assert e.value.code == "forbidden_function"


def test_schema_qualified_forbidden_function():
    with pytest.raises(QueryRejected) as e:
        validate_select("SELECT pg_catalog.pg_sleep(1)", "postgres")
    assert e.value.code == "forbidden_function"

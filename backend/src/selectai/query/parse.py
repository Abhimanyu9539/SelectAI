"""Parse check: exactly one read-only SELECT, nothing that writes or locks."""

from dataclasses import dataclass
from typing import Literal

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError
from sqlglot.optimizer.scope import traverse_scope

Dialect = Literal["postgres"]

FORBIDDEN_FUNCTIONS = frozenset({
    "dblink", "pg_read_file", "pg_read_binary_file", "pg_ls_dir", "pg_sleep",
    "pg_terminate_backend", "pg_cancel_backend", "lo_import", "lo_export",
    # These read a table named in a string or run SQL given as a string, so the
    # allow-list (access.py) never sees the table.
    "table_to_xml", "table_to_xmlschema", "table_to_xml_and_xmlschema",
    "query_to_xml", "query_to_xmlschema", "query_to_xml_and_xmlschema",
    "cursor_to_xml", "cursor_to_xmlschema",
    "schema_to_xml", "schema_to_xmlschema", "schema_to_xml_and_xmlschema",
    "database_to_xml", "database_to_xmlschema", "database_to_xml_and_xmlschema",
    "ts_stat",
})

WRITE_NODES = (
    exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Create,
    exp.Drop, exp.Alter, exp.TruncateTable, exp.Command,
)


class QueryRejected(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class ParsedQuery:
    expression: exp.Expression
    dialect: Dialect
    tables: frozenset[str]


def validate_select(sql: str, dialect: Dialect) -> ParsedQuery:
    try:
        statements = [s for s in sqlglot.parse(sql, read=dialect) if s is not None]
    except SqlglotError as e:
        first_line = str(e).splitlines()[0] if str(e) else "unknown error"
        raise QueryRejected("parse_error", f"The SQL could not be parsed: {first_line}. Write one valid PostgreSQL SELECT statement.")
    if not statements:
        raise QueryRejected("parse_error", "The SQL is empty. Write one PostgreSQL SELECT statement.")
    if len(statements) > 1:
        raise QueryRejected("multiple_statements", "Send exactly one SELECT statement, with no semicolon-separated statements after it.")

    root = statements[0]
    if not isinstance(root, (exp.Select, exp.SetOperation)):
        raise QueryRejected("not_select", "Only SELECT queries are allowed (CTEs and UNION are fine). Rewrite it as a single SELECT.")

    if root.find(*WRITE_NODES):
        raise QueryRejected("writes_data", "The query contains a statement that changes data. Only read-only SELECT queries are allowed.")
    if root.find(exp.Into):
        raise QueryRejected("select_into", "SELECT ... INTO creates a table and isn't allowed. Remove the INTO clause.")
    if root.find(exp.Lock):
        raise QueryRejected("locking", "FOR UPDATE and FOR SHARE lock rows and aren't allowed. Remove the locking clause.")
    for func in root.find_all(exp.Func):
        name = _function_name(func)
        if name in FORBIDDEN_FUNCTIONS:
            raise QueryRejected("forbidden_function", f"The function {name} isn't allowed. Rewrite the query without it.")

    return ParsedQuery(expression=root, dialect=dialect, tables=_table_names(root))


def _function_name(func: exp.Func) -> str:
    return (func.name if isinstance(func, exp.Anonymous) else func.sql_name()).lower()


def _table_names(root: exp.Expression) -> frozenset[str]:
    # A table node is a CTE reference only where scope analysis sees that CTE,
    # so "WITH payroll AS (SELECT * FROM payroll) ..." still counts the real payroll table.
    cte_refs = {
        id(table)
        for scope in traverse_scope(root)
        for table in scope.tables
        if not table.db and table.name in scope.cte_sources
    }
    return frozenset(
        table.name.lower()
        for table in root.find_all(exp.Table)
        if table.name and id(table) not in cte_refs
    )

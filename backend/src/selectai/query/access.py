"""Table allow-list and denied columns: for a query about to run, and for a viewer of someone else's answer."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlglot import exp

from selectai.connections.registry import AccessPolicy
from selectai.query.parse import ParsedQuery, QueryRejected

if TYPE_CHECKING:  # catalog.py imports this module, for can_see_tables
    from selectai.catalog.catalog import Catalog


def check_access(parsed: ParsedQuery, catalog: Catalog, policy: AccessPolicy) -> None:
    """Raise QueryRejected if the query uses a table or column this role may not see."""
    # The catalog holds schema public only, so a table in any other schema is unknown.
    for table in parsed.expression.find_all(exp.Table):
        if table.db and table.db.lower() != "public":
            raise _unknown_table(f"{table.db}.{table.name}")

    known = {t.name.lower() for t in catalog.tables}
    for name in sorted(parsed.tables):
        if name not in known or (policy.allowed_tables is not None and name not in policy.allowed_tables):
            raise _unknown_table(name)

    # Deliberately cautious: a denied column name is refused whatever table or alias it is written with.
    denied_by_table: dict[str, set[str]] = {}
    for entry in policy.denied_columns:
        table, _, column = entry.lower().partition(".")
        if table in parsed.tables:
            denied_by_table.setdefault(table, set()).add(column)
    if not denied_by_table:
        return
    denied_names = set().union(*denied_by_table.values())

    # A bare table name or alias is a whole-row reference in Postgres: it carries every column.
    row_names = set()
    for table in parsed.expression.find_all(exp.Table):
        if table.name.lower() in denied_by_table:
            row_names |= {table.name.lower(), table.alias.lower()} - {""}

    for column in parsed.expression.find_all(exp.Column):
        name = column.name.lower()
        if name in denied_names:
            raise QueryRejected("denied_column", f"Column '{name}' isn't available on this connection. Use only the columns describe_tables lists.")
        if not column.table and name in row_names:
            raise QueryRejected("denied_column", f"'{name}' stands for a whole row, and some of its columns aren't available. List the columns you need.")

    for star in parsed.expression.find_all(exp.Star):
        if not isinstance(star.parent, exp.Count):  # COUNT(*) reads no column values
            table = sorted(denied_by_table)[0]
            raise QueryRejected("select_star_denied", f"List the columns you need; some columns of {table} aren't available.")


def can_see_tables(policy: AccessPolicy, tables: set[str]) -> bool:
    """True if the policy allows every one of these tables and denies no column in any of them."""
    allowed = policy.allowed_tables is None or tables <= policy.allowed_tables
    with_denied_columns = {entry.lower().partition(".")[0] for entry in policy.denied_columns}
    return allowed and tables.isdisjoint(with_denied_columns)


def _unknown_table(name: str) -> QueryRejected:
    # Same message whether the table is missing or hidden, so hidden tables aren't revealed.
    return QueryRejected("unknown_table", f"Table '{name}' isn't available on this connection. Use search_schema to find the right table.")

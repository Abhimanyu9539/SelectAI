"""Runner: runs one checked SELECT on a target database, read-only and with a timeout."""

import time
from dataclasses import dataclass
from functools import lru_cache

import psycopg
from sqlalchemy import Engine, create_engine
from sqlalchemy.exc import DBAPIError


@dataclass
class RawResult:
    columns: list[str]
    rows: list[tuple]
    truncated: bool
    duration_s: float


class QueryTimeout(Exception):
    pass


class QueryFailed(Exception):
    """The message is the first line of the database's error, never the URL or password."""


@lru_cache
def get_engine(url: str) -> Engine:
    # pool_pre_ping: a pooled connection the database dropped (restart, rebuild) is replaced, not used.
    return create_engine(url, pool_pre_ping=True)


def run_select(url: str, sql: str, timeout_s: int, max_rows: int) -> RawResult:
    """Sync: callers run it in a thread. `truncated` is set when more than max_rows rows came back."""
    start = time.monotonic()
    try:
        with get_engine(url).begin() as conn:
            conn.exec_driver_sql("SET TRANSACTION READ ONLY")
            conn.exec_driver_sql(f"SET LOCAL statement_timeout = {int(timeout_s * 1000)}")
            # Doubled: psycopg reads a bare % as a placeholder (LIKE 'Mill%' would fail, '%s' would change).
            result = conn.exec_driver_sql(sql.replace("%", "%%"))
            columns = list(result.keys())
            rows = [tuple(row) for row in result.fetchmany(max_rows + 1)]
    except DBAPIError as e:
        raise query_error(e, timeout_s) from None
    return RawResult(columns, rows[:max_rows], len(rows) > max_rows, time.monotonic() - start)


def query_error(e: DBAPIError, timeout_s: int) -> QueryTimeout | QueryFailed:
    """The QueryTimeout or QueryFailed for a database error, with no connection details in its message."""
    if isinstance(e.orig, psycopg.errors.QueryCanceled):
        return QueryTimeout(f"The query ran longer than {timeout_s} seconds and was stopped.")
    if isinstance(e.orig, psycopg.OperationalError) and e.orig.sqlstate is None:
        # Connecting failed; libpq's message names the host, port and user.
        return QueryFailed("The database couldn't be reached. Try again in a moment.")
    return QueryFailed(str(e.orig).splitlines()[0])

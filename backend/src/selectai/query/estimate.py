"""Scan estimate: how many rows a query would read, from EXPLAIN, without running it."""

from sqlalchemy import Connection, text

INDEX_SCANS = {"Index Scan", "Index Only Scan", "Bitmap Heap Scan"}


def estimate_rows_scanned(conn: Connection, sql: str) -> int:
    """Rows the query would read. Sync: callers run it in a thread. Pass the uncapped SQL.

    A nested loop's inner side is counted once, not once per outer row, so joins can be under-counted;
    the statement timeout is the backstop.
    """
    # Doubled: psycopg reads a bare % as a placeholder (LIKE 'Mill%' would fail).
    plan = conn.exec_driver_sql(f"EXPLAIN (FORMAT JSON) {sql.replace('%', '%%')}").scalar()
    reltuples = dict(conn.execute(text(
        "SELECT c.relname, c.reltuples FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
        " WHERE n.nspname = 'public'"
    )).all())
    return rows_scanned_from_plan(plan[0]["Plan"], reltuples)


def rows_scanned_from_plan(node: dict, reltuples: dict[str, float]) -> int:
    """A Seq Scan reads its whole table; index scans read their Plan Rows. Walks every node through Plans."""
    rows = 0.0
    if node["Node Type"] == "Seq Scan":
        # reltuples is -1 for a table that was never analyzed; the planner's own estimate is then the best we have.
        rows = max(reltuples.get(node["Relation Name"], -1.0), node["Plan Rows"])
    elif node["Node Type"] in INDEX_SCANS:
        rows = node["Plan Rows"]
    return int(rows) + sum(rows_scanned_from_plan(child, reltuples) for child in node.get("Plans", []))


def estimate_seconds(rows: int, rows_per_second: float) -> float:
    return round(rows / rows_per_second, 1)


def describe_duration(seconds: float) -> str:
    if seconds < 1:
        return "under a second"
    if seconds < 90:
        return f"about {round(seconds)} seconds"
    return f"about {round(seconds / 60)} minutes"

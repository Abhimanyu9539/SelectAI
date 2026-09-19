"""Staff never receive SQL: every response that can carry it goes through redact_for."""

from typing import Any

SQL_KEYS = frozenset({"sql", "final_sql", "narrower_sql"})


def redact_for(role: str, data: Any) -> Any:
    """For staff, a copy without any key named sql, final_sql or narrower_sql, at any depth. For admin, the data."""
    if role == "admin":
        return data
    return _without_sql(data)


def _without_sql(data: Any) -> Any:
    if isinstance(data, dict):
        return {k: _without_sql(v) for k, v in data.items() if k not in SQL_KEYS}
    if isinstance(data, list):
        return [_without_sql(v) for v in data]
    return data

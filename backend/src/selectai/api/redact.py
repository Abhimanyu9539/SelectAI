"""Staff never receive SQL: every response that can carry it goes through redact_for."""

import re
from typing import Any

from selectai.agent.streaming import SQL_START

SQL_KEYS = frozenset({"sql", "final_sql", "narrower_sql"})
# SQL that the model wrote inside a sentence.
SQL_IN_TEXT = re.compile(SQL_START + r".+?\bfrom\b", re.IGNORECASE | re.DOTALL)
HIDDEN = "This part contains SQL, which only admins can see."


def redact_for(role: str, data: Any) -> Any:
    """For staff, a copy without any key named sql, final_sql or narrower_sql, at any depth, and with HIDDEN in place
    of each text that contains SQL. For admin, the data.
    """
    if role == "admin":
        return data
    return _without_sql(data)


def _without_sql(data: Any) -> Any:
    if isinstance(data, dict):
        return {k: _without_sql(v) for k, v in data.items() if k not in SQL_KEYS}
    if isinstance(data, list):
        return [_without_sql(v) for v in data]
    if isinstance(data, str) and SQL_IN_TEXT.search(data):
        return HIDDEN
    return data

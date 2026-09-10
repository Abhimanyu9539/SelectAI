"""Approval hash: the same query, user and connection always give the same hash."""

import hashlib
from uuid import UUID

from selectai.query.parse import ParsedQuery


def normalize_sql(parsed: ParsedQuery) -> str:
    """One spelling per query: no comments, single spaces, unquoted names lowercased. String values are kept as written."""
    return parsed.expression.sql(dialect=parsed.dialect, normalize=True, comments=False)


def approval_hash(connection_id: str, user_id: UUID, normalized_sql: str) -> str:
    return hashlib.sha256(f"{connection_id}\n{user_id}\n{normalized_sql}".encode()).hexdigest()

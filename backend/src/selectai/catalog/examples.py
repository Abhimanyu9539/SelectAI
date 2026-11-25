"""Verified examples: questions with SQL that an admin approved, for the agent to follow on similar questions."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from selectai.appdb.models import VerifiedExample
from selectai.catalog.catalog import load_catalog
from selectai.connections.registry import AccessPolicy
from selectai.query.access import check_access
from selectai.query.parse import validate_select

Source = Literal["feedback", "saved_query", "manual"]

# Everything is visible here: who may see an example is decided when the prompt is built. Nothing runs, so no limit.
OPEN = AccessPolicy(allowed_tables=None, denied_columns=frozenset(), scan_limit=0)


class ExampleRow(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    connection_id: str
    question: str
    sql: str
    tables: list[str]
    source: Source
    approved_by: uuid.UUID
    created_at: datetime


async def list_examples(session: AsyncSession, connection_id: str) -> list[ExampleRow]:
    rows = await session.scalars(
        select(VerifiedExample).where(VerifiedExample.connection_id == connection_id).order_by(VerifiedExample.id)
    )
    return [ExampleRow.model_validate(r) for r in rows]


async def create_example(
    session: AsyncSession, connection_id: str, question: str, sql: str, source: Source, approved_by: uuid.UUID
) -> ExampleRow:
    """Check the SQL, then add the example and commit. Raises QueryRejected, or UnknownConnection."""
    row = VerifiedExample(
        connection_id=connection_id,
        question=question,
        sql=sql,
        tables=await _checked_tables(session, connection_id, sql),
        source=source,
        approved_by=approved_by,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)  # loads the server default: created_at
    return ExampleRow.model_validate(row)


async def update_example(session: AsyncSession, id: int, question: str, sql: str, approved_by: uuid.UUID) -> ExampleRow:
    """Check the new SQL, then change the example and commit. Who changes it approves it from then on.

    Raises LookupError for an unknown id, or QueryRejected.
    """
    row = await session.get(VerifiedExample, id)
    if row is None:
        raise LookupError(f"no verified example with id {id}")
    row.tables = await _checked_tables(session, row.connection_id, sql)
    row.question = question
    row.sql = sql
    row.approved_by = approved_by
    await session.commit()
    return ExampleRow.model_validate(row)


async def delete_example(session: AsyncSession, id: int) -> None:
    """Delete it and commit. Raises LookupError for an unknown id."""
    result = await session.execute(delete(VerifiedExample).where(VerifiedExample.id == id))
    if result.rowcount == 0:
        raise LookupError(f"no verified example with id {id}")
    await session.commit()


async def _checked_tables(session: AsyncSession, connection_id: str, sql: str) -> list[str]:
    """The tables a valid SELECT on this connection reads. Raises QueryRejected for anything else."""
    catalog = await load_catalog(session, connection_id, OPEN)
    parsed = validate_select(sql, catalog.connection.dialect)
    check_access(parsed, catalog, OPEN)
    return sorted(parsed.tables)

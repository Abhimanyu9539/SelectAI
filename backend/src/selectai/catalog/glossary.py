"""Business terms per connection: read from glossary.yaml, seeded into glossary_terms, edited by admins, and loaded
back for the agent. One glossary_terms row is one meaning of a term."""

from dataclasses import dataclass
from itertools import groupby
from operator import attrgetter
from pathlib import Path
from typing import Annotated

import yaml
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import delete, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from selectai.appdb.models import GlossaryTerm
from selectai.synth.descriptions import SCHEMA_DIR

GLOSSARY_PATH = SCHEMA_DIR / "glossary.yaml"


@dataclass
class GlossaryMeaning:
    label: str
    detail: str
    tables: list[str]
    columns: list[str]  # "table.column"
    sql_snippet: str | None = None  # how to compute it, for the agent


@dataclass
class GlossaryEntry:
    term: str
    meanings: list[GlossaryMeaning]


class GlossaryIn(BaseModel):
    """One meaning of a term, as an admin sets it."""

    connection_id: str
    term: Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, min_length=1)]
    meaning_label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    detail: Annotated[str, StringConstraints(strip_whitespace=True)]
    tables: list[str] = Field(min_length=1)
    columns: list[str]  # "table.column"
    sql_snippet: str | None = None


class MeaningRow(BaseModel):
    id: int
    label: str
    detail: str
    tables: list[str]
    columns: list[str]
    sql_snippet: str | None


class TermRow(BaseModel):
    term: str
    meanings: list[MeaningRow]


class MeaningExists(ValueError):
    """The connection already has this term with this label."""


def load_glossary_file(path: Path = GLOSSARY_PATH) -> dict[str, list[GlossaryEntry]]:
    """Read glossary.yaml: {connection_id: [{term, meanings: [{label, detail, tables, columns}]}]}."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return {
        conn_id: [GlossaryEntry(e["term"], [GlossaryMeaning(**m) for m in e["meanings"]]) for e in entries]
        for conn_id, entries in data.items()
    }


async def seed_glossary(session: AsyncSession, path: Path = GLOSSARY_PATH) -> int:
    """Replace each listed connection's terms with the file's, one row per meaning. Returns the row count."""
    rows = 0
    for conn_id, entries in load_glossary_file(path).items():
        await session.execute(delete(GlossaryTerm).where(GlossaryTerm.connection_id == conn_id))
        values = [
            {"connection_id": conn_id, "term": e.term, "meaning_label": m.label, "detail": m.detail,
             "tables": m.tables, "columns": m.columns, "sql_snippet": m.sql_snippet}
            for e in entries for m in e.meanings
        ]
        await session.execute(insert(GlossaryTerm), values)
        rows += len(values)
    await session.commit()
    return rows


async def load_glossary(session: AsyncSession, connection_id: str) -> list[GlossaryEntry]:
    """A connection's terms, with their meanings by id: a changed meaning keeps its place, a new one goes last."""
    rows = await session.scalars(
        select(GlossaryTerm).where(GlossaryTerm.connection_id == connection_id).order_by(GlossaryTerm.id)
    )
    entries: dict[str, GlossaryEntry] = {}
    for r in rows:
        entry = entries.setdefault(r.term, GlossaryEntry(r.term, []))
        entry.meanings.append(GlossaryMeaning(r.meaning_label, r.detail, r.tables, r.columns, r.sql_snippet))
    return list(entries.values())


async def list_terms(session: AsyncSession, connection_id: str) -> list[TermRow]:
    """For the admin page: the terms in alphabetical order, each with its meanings by id."""
    rows = await session.scalars(
        select(GlossaryTerm)
        .where(GlossaryTerm.connection_id == connection_id)
        .order_by(GlossaryTerm.term, GlossaryTerm.id)
    )
    by_term = groupby(rows, key=attrgetter("term"))
    return [TermRow(term=term, meanings=[_meaning_row(r) for r in group]) for term, group in by_term]


async def create_term(session: AsyncSession, body: GlossaryIn) -> MeaningRow:
    """Add a meaning and commit. Raises MeaningExists for a repeated term and label."""
    await _check_not_repeated(session, body)
    row = GlossaryTerm(**body.model_dump())
    session.add(row)
    await session.commit()
    return _meaning_row(row)


async def update_term(session: AsyncSession, id: int, body: GlossaryIn) -> MeaningRow:
    """Replace a meaning and commit. Raises LookupError for an unknown id, MeaningExists for a repeated meaning."""
    row = await session.get(GlossaryTerm, id)
    if row is None:
        raise LookupError(f"no glossary meaning with id {id}")
    await _check_not_repeated(session, body, excluding=id)
    for name, value in body.model_dump().items():
        setattr(row, name, value)
    await session.commit()
    return _meaning_row(row)


async def delete_term(session: AsyncSession, id: int) -> None:
    """Delete one meaning and commit. A term goes with its last meaning. Raises LookupError for an unknown id."""
    result = await session.execute(delete(GlossaryTerm).where(GlossaryTerm.id == id))
    if result.rowcount == 0:
        raise LookupError(f"no glossary meaning with id {id}")
    await session.commit()


async def _check_not_repeated(session: AsyncSession, body: GlossaryIn, excluding: int | None = None) -> None:
    query = select(GlossaryTerm.id).where(
        GlossaryTerm.connection_id == body.connection_id,
        GlossaryTerm.term == body.term,
        GlossaryTerm.meaning_label == body.meaning_label,
    )
    if excluding is not None:
        query = query.where(GlossaryTerm.id != excluding)
    if await session.scalar(query.limit(1)) is not None:
        raise MeaningExists("That meaning already exists for this term.")


def _meaning_row(row: GlossaryTerm) -> MeaningRow:
    return MeaningRow(
        id=row.id,
        label=row.meaning_label,
        detail=row.detail,
        tables=row.tables,
        columns=row.columns,
        sql_snippet=row.sql_snippet,
    )

"""Business terms per connection: read from glossary.yaml, seeded into glossary_terms, loaded back for the agent."""

from dataclasses import dataclass
from pathlib import Path

import yaml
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


@dataclass
class GlossaryEntry:
    term: str
    meanings: list[GlossaryMeaning]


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
             "tables": m.tables, "columns": m.columns}
            for e in entries for m in e.meanings
        ]
        await session.execute(insert(GlossaryTerm), values)
        rows += len(values)
    await session.commit()
    return rows


async def load_glossary(session: AsyncSession, connection_id: str) -> list[GlossaryEntry]:
    """A connection's terms, with their meanings in the order they were seeded."""
    rows = await session.scalars(
        select(GlossaryTerm).where(GlossaryTerm.connection_id == connection_id).order_by(GlossaryTerm.id)
    )
    entries: dict[str, GlossaryEntry] = {}
    for r in rows:
        entry = entries.setdefault(r.term, GlossaryEntry(r.term, []))
        entry.meanings.append(GlossaryMeaning(r.meaning_label, r.detail, r.tables, r.columns))
    return list(entries.values())

"""What the agent knows about one connection: its tables, columns, business terms and verified examples, cut down to
what a role may see."""

import re
from collections import defaultdict
from dataclasses import dataclass, field, replace

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from selectai.appdb.models import SchemaColumn, SchemaTable, VerifiedExample
from selectai.catalog.glossary import GlossaryEntry, GlossaryMeaning, load_glossary
from selectai.catalog.sync import ColumnInfo, TableInfo
from selectai.config import get_settings
from selectai.connections.registry import AccessPolicy, ConnectionInfo, get_connection
from selectai.query.access import can_see_tables


@dataclass
class ExampleEntry:
    """A question and its SQL, which an admin approved."""

    question: str
    sql: str
    tables: list[str]  # the tables the SQL reads


@dataclass
class Catalog:
    connection: ConnectionInfo
    tables: list[TableInfo]
    glossary: list[GlossaryEntry]
    examples: list[ExampleEntry] = field(default_factory=list)


def filter_catalog(c: Catalog, policy: AccessPolicy) -> Catalog:
    """A copy without the tables and columns the policy hides.

    Nothing left may name a hidden table: references to one are cleared, and glossary meanings that use a
    hidden table or a denied column are dropped (and a term with no meanings left goes too). A meaning that stays
    loses its SQL snippet if the snippet names something hidden. A verified example stays only if the policy shows
    all of every table it reads.
    """

    def table_allowed(name: str) -> bool:
        return policy.allowed_tables is None or name in policy.allowed_tables

    def visible_column(col: ColumnInfo) -> ColumnInfo:
        if col.references and not table_allowed(col.references.split(".")[0]):
            return replace(col, references=None)
        return col

    tables = [
        replace(
            t, columns=[visible_column(col) for col in t.columns if f"{t.name}.{col.name}" not in policy.denied_columns]
        )
        for t in c.tables
        if table_allowed(t.name)
    ]

    def meaning_allowed(m: GlossaryMeaning) -> bool:
        # A column's table counts too: an admin can name a column whose table isn't in the meaning's tables.
        names = [*m.tables, *(col.split(".")[0] for col in m.columns)]
        return all(table_allowed(t) for t in names) and not policy.denied_columns & set(m.columns)

    denied = {entry.lower().partition(".")[2] for entry in policy.denied_columns}
    hidden_names = (_names(c.tables) - _names(tables)) | denied

    def visible_snippet(m: GlossaryMeaning) -> GlossaryMeaning:
        # A snippet can be any piece of SQL, so it is checked word by word instead of parsed.
        if m.sql_snippet and hidden_names & set(re.findall(r"\w+", m.sql_snippet.lower())):
            return replace(m, sql_snippet=None)
        return m

    glossary = []
    for entry in c.glossary:
        meanings = [visible_snippet(m) for m in entry.meanings if meaning_allowed(m)]
        if meanings:
            glossary.append(replace(entry, meanings=meanings))

    examples = [e for e in c.examples if can_see_tables(policy, set(e.tables))]
    return Catalog(c.connection, tables, glossary, examples)


def _names(tables: list[TableInfo]) -> set[str]:
    """Every table and column name, in lower case."""
    return {name.lower() for t in tables for name in (t.name, *(col.name for col in t.columns))}


async def load_catalog(session: AsyncSession, connection_id: str, policy: AccessPolicy) -> Catalog:
    """Load the synced schema, the glossary and the verified examples from the app database, filtered by the policy."""
    connection = await get_connection(session, connection_id)

    columns = await session.scalars(
        select(SchemaColumn)
        .join(SchemaTable, SchemaColumn.table_id == SchemaTable.id)
        .where(SchemaTable.connection_id == connection_id)
        .order_by(SchemaColumn.ordinal)
    )
    by_table: dict[int, list[ColumnInfo]] = defaultdict(list)
    for col in columns:
        by_table[col.table_id].append(
            ColumnInfo(col.name, col.data_type, col.is_primary_key, col.references, col.description, col.ordinal)
        )
    table_rows = await session.scalars(
        select(SchemaTable).where(SchemaTable.connection_id == connection_id).order_by(SchemaTable.name)
    )
    tables = [TableInfo(t.name, t.description, t.row_count_estimate, by_table[t.id]) for t in table_rows]

    glossary = await load_glossary(session, connection_id)
    examples = await _load_examples(session, connection_id)
    return filter_catalog(Catalog(connection, tables, glossary, examples), policy)


async def _load_examples(session: AsyncSession, connection_id: str) -> list[ExampleEntry]:
    """The newest max_prompt_examples, oldest first: a new one goes last in the prompt."""
    rows = await session.scalars(
        select(VerifiedExample)
        .where(VerifiedExample.connection_id == connection_id)
        .order_by(VerifiedExample.id.desc())
        .limit(get_settings().max_prompt_examples)
    )
    return [ExampleEntry(r.question, r.sql, r.tables) for r in reversed(rows.all())]


async def unknown_names(session: AsyncSession, connection_id: str, tables: list[str], columns: list[str]) -> list[str]:
    """The tables, then the "table.column" names, that aren't in the connection's synced schema, in the order given."""
    rows = await session.execute(
        select(SchemaTable.name, SchemaColumn.name)
        .outerjoin(SchemaColumn, SchemaColumn.table_id == SchemaTable.id)
        .where(SchemaTable.connection_id == connection_id)
    )
    known_tables, known_columns = set(), set()
    for table, column in rows:
        known_tables.add(table)
        if column is not None:
            known_columns.add(f"{table}.{column}")
    return [t for t in tables if t not in known_tables] + [c for c in columns if c not in known_columns]


def render_catalog_text(c: Catalog) -> str:
    """One line per table, sorted by name: `- coils (~17,280 rows): <description>`."""
    return "\n".join(
        f"- {t.name} (~{t.row_count_estimate:,} rows): {t.description}" for t in sorted(c.tables, key=lambda t: t.name)
    )


def render_glossary_text(c: Catalog) -> str:
    """One line per term: `- "scrap": 1) Coil scrap by weight (coil_scrap); 2) ...`.

    Terms are in alphabetical order and meanings by id, as load_glossary reads them, so the text (and with it the
    cached prompt) changes only when a term does.
    """
    lines = []
    for entry in sorted(c.glossary, key=lambda e: e.term):
        meanings = "; ".join(f"{i}) {m.label} ({', '.join(m.tables)})" for i, m in enumerate(entry.meanings, start=1))
        lines.append(f'- "{entry.term}": {meanings}')
    return "\n".join(lines)


def render_examples_text(c: Catalog) -> str:
    """A heading, then each example's question and SQL, in the order loaded (by id) and separated by blank lines."""
    heading = "Verified examples (questions answered correctly before, with their SQL):"
    return "\n\n".join([heading, *(f"Q: {e.question}\nSQL:\n{e.sql.strip()}" for e in c.examples)])

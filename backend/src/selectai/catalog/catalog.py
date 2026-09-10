"""What the agent knows about one connection: its tables, columns and business terms, cut down to what a role may see."""

from collections import defaultdict
from dataclasses import dataclass, replace

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from selectai.appdb.models import SchemaColumn, SchemaTable
from selectai.catalog.glossary import GlossaryEntry, load_glossary
from selectai.catalog.sync import ColumnInfo, TableInfo
from selectai.connections.registry import AccessPolicy, ConnectionInfo, get_connection


@dataclass
class Catalog:
    connection: ConnectionInfo
    tables: list[TableInfo]
    glossary: list[GlossaryEntry]


def filter_catalog(c: Catalog, policy: AccessPolicy) -> Catalog:
    """A copy without the tables and columns the policy hides.

    Nothing left may name a hidden table: references to one are cleared, and glossary meanings that use a
    hidden table or a denied column are dropped (and a term with no meanings left goes too).
    """

    def table_allowed(name: str) -> bool:
        return policy.allowed_tables is None or name in policy.allowed_tables

    def visible_column(col: ColumnInfo) -> ColumnInfo:
        if col.references and not table_allowed(col.references.split(".")[0]):
            return replace(col, references=None)
        return col

    tables = [
        replace(t, columns=[visible_column(col) for col in t.columns
                            if f"{t.name}.{col.name}" not in policy.denied_columns])
        for t in c.tables if table_allowed(t.name)
    ]
    glossary = []
    for entry in c.glossary:
        meanings = [m for m in entry.meanings
                    if all(table_allowed(t) for t in m.tables) and not policy.denied_columns & set(m.columns)]
        if meanings:
            glossary.append(replace(entry, meanings=meanings))
    return Catalog(c.connection, tables, glossary)


async def load_catalog(session: AsyncSession, connection_id: str, policy: AccessPolicy) -> Catalog:
    """Load the synced schema and the glossary from the app database, filtered by the policy."""
    connection = await get_connection(session, connection_id)

    columns = await session.scalars(
        select(SchemaColumn).join(SchemaTable, SchemaColumn.table_id == SchemaTable.id)
        .where(SchemaTable.connection_id == connection_id).order_by(SchemaColumn.ordinal)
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

    return filter_catalog(Catalog(connection, tables, await load_glossary(session, connection_id)), policy)


def render_catalog_text(c: Catalog) -> str:
    """One line per table, sorted by name: `- coils (~17,280 rows): <description>`."""
    return "\n".join(
        f"- {t.name} (~{t.row_count_estimate:,} rows): {t.description}"
        for t in sorted(c.tables, key=lambda t: t.name)
    )


def render_glossary_text(c: Catalog) -> str:
    """One line per term, sorted: `- "scrap": 1) Coil scrap by weight (coil_scrap); 2) ...`."""
    lines = []
    for entry in sorted(c.glossary, key=lambda e: e.term):
        meanings = "; ".join(f"{i}) {m.label} ({', '.join(m.tables)})" for i, m in enumerate(entry.meanings, start=1))
        lines.append(f'- "{entry.term}": {meanings}')
    return "\n".join(lines)

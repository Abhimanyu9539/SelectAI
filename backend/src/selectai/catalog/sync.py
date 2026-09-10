"""Read a target database's tables, columns, keys and descriptions into schema_tables and schema_columns."""

import asyncio
from dataclasses import dataclass

from sqlalchemy import Connection, create_engine, delete, func, insert, text
from sqlalchemy.ext.asyncio import AsyncSession

from selectai.appdb.models import SchemaColumn, SchemaTable

SCHEMA = "public"

# One row per column, with its table's description and row-count estimate.
# reltuples is -1 for a table that was never analyzed, hence greatest(..., 0).
COLUMNS_SQL = text("""
    SELECT col.table_name,
           coalesce(obj_description(cls.oid, 'pg_class'), '') AS table_description,
           greatest(cls.reltuples, 0)::bigint AS row_count_estimate,
           col.column_name,
           col.data_type,
           col.ordinal_position,
           coalesce(col_description(cls.oid, att.attnum), '') AS column_description
    FROM information_schema.columns col
    JOIN pg_namespace ns ON ns.nspname = col.table_schema
    JOIN pg_class cls ON cls.relnamespace = ns.oid AND cls.relname = col.table_name
    JOIN pg_attribute att ON att.attrelid = cls.oid AND att.attname = col.column_name
    WHERE col.table_schema = :schema AND cls.relkind IN ('r', 'p')
    ORDER BY col.table_name, col.ordinal_position
""")

# One row per column of each primary key ('p') and foreign key ('f'). Read from pg_constraint because
# information_schema.table_constraints hides constraints from a role that only has SELECT.
# unnest(conkey, confkey) pairs each column with the column it references (NULL for a primary key).
KEYS_SQL = text("""
    SELECT con.contype, src.relname AS table_name, src_att.attname AS column_name,
           ref.relname AS ref_table, ref_att.attname AS ref_column
    FROM pg_constraint con
    JOIN pg_class src ON src.oid = con.conrelid
    JOIN pg_namespace ns ON ns.oid = src.relnamespace
    CROSS JOIN LATERAL unnest(con.conkey, con.confkey) AS k(attnum, ref_attnum)
    JOIN pg_attribute src_att ON src_att.attrelid = con.conrelid AND src_att.attnum = k.attnum
    LEFT JOIN pg_class ref ON ref.oid = con.confrelid
    LEFT JOIN pg_attribute ref_att ON ref_att.attrelid = con.confrelid AND ref_att.attnum = k.ref_attnum
    WHERE ns.nspname = :schema AND con.contype IN ('p', 'f')
""")


@dataclass
class ColumnInfo:
    name: str
    data_type: str
    is_primary_key: bool
    references: str | None  # "table.column"
    description: str
    ordinal: int


@dataclass
class TableInfo:
    name: str
    description: str
    row_count_estimate: int
    columns: list[ColumnInfo]


def introspect(conn: Connection) -> list[TableInfo]:
    """Read every table in the public schema. Works with the read-only login."""
    primary_keys: set[tuple[str, str]] = set()
    references: dict[tuple[str, str], str] = {}
    for kind, table, column, ref_table, ref_column in conn.execute(KEYS_SQL, {"schema": SCHEMA}):
        if kind == "p":
            primary_keys.add((table, column))
        else:
            references[(table, column)] = f"{ref_table}.{ref_column}"

    tables: dict[str, TableInfo] = {}
    for row in conn.execute(COLUMNS_SQL, {"schema": SCHEMA}).mappings():
        name = row["table_name"]
        if name not in tables:
            tables[name] = TableInfo(name, row["table_description"], row["row_count_estimate"], [])
        key = (name, row["column_name"])
        tables[name].columns.append(ColumnInfo(
            name=row["column_name"],
            data_type=row["data_type"],
            is_primary_key=key in primary_keys,
            references=references.get(key),
            description=row["column_description"],
            ordinal=row["ordinal_position"],
        ))
    return list(tables.values())


def _introspect_url(url: str) -> list[TableInfo]:
    engine = create_engine(url)
    try:
        with engine.connect() as conn:
            return introspect(conn)
    finally:
        engine.dispose()


async def sync_schema(session: AsyncSession, connection_id: str, target_url: str) -> int:
    """Replace this connection's schema rows with what the target database has now. Returns the table count."""
    tables = await asyncio.to_thread(_introspect_url, target_url)

    # Deleting a table row deletes its columns too (ON DELETE CASCADE). All of this commits as one transaction.
    await session.execute(delete(SchemaTable).where(SchemaTable.connection_id == connection_id))
    for table in tables:
        table_id = await session.scalar(
            insert(SchemaTable).values(
                connection_id=connection_id, schema_name=SCHEMA, name=table.name, description=table.description,
                row_count_estimate=table.row_count_estimate, synced_at=func.now(),
            ).returning(SchemaTable.id)
        )
        await session.execute(insert(SchemaColumn), [
            {"table_id": table_id, "name": c.name, "data_type": c.data_type, "is_primary_key": c.is_primary_key,
             "references": c.references, "description": c.description, "ordinal": c.ordinal}
            for c in table.columns
        ])
    await session.commit()
    return len(tables)

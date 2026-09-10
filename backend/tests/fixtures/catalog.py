"""A Catalog built from the schema files, so unit tests don't need a database."""

import sqlglot
from sqlglot import exp

from selectai.catalog.catalog import Catalog
from selectai.catalog.glossary import load_glossary_file
from selectai.catalog.sync import ColumnInfo, TableInfo
from selectai.connections.registry import ConnectionInfo
from selectai.synth.descriptions import SCHEMA_DIR, load_descriptions


def catalog_from_files(db: str) -> Catalog:
    """Tables, columns and keys from <db>.sql, descriptions from <db>.yaml, terms from glossary.yaml.

    Row counts are 0. Types are sqlglot's spelling ("int", "varchar(20)"), not Postgres's ("integer").
    """
    descriptions = load_descriptions(SCHEMA_DIR / f"{db}.yaml")
    tables = []
    for statement in sqlglot.parse((SCHEMA_DIR / f"{db}.sql").read_text(encoding="utf-8"), read="postgres"):
        if not isinstance(statement, exp.Create) or statement.args.get("kind") != "TABLE":
            continue
        name = statement.this.this.name
        column_defs = [c for c in statement.this.expressions if isinstance(c, exp.ColumnDef)]
        columns = [_column(c, i, descriptions[name].columns[c.name]) for i, c in enumerate(column_defs, start=1)]
        tables.append(TableInfo(name, descriptions[name].description, 0, columns))
    connection = ConnectionInfo(db, db.upper(), "postgresql", "postgres", None)
    return Catalog(connection, tables, load_glossary_file()[db])


def _column(col: exp.ColumnDef, ordinal: int, description: str) -> ColumnInfo:
    kinds = [c.kind for c in col.constraints]
    ref = next((k.this for k in kinds if isinstance(k, exp.Reference)), None)  # Schema(table, [column])
    return ColumnInfo(
        name=col.name,
        data_type=col.args["kind"].sql("postgres").lower(),
        is_primary_key=any(isinstance(k, exp.PrimaryKeyColumnConstraint) for k in kinds),
        references=f"{ref.this.name}.{ref.expressions[0].name}" if ref else None,
        description=description,
        ordinal=ordinal,
    )

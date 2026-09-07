from dataclasses import dataclass
from pathlib import Path

import sqlglot
import yaml
from sqlglot import exp

SCHEMA_DIR = Path(__file__).parent / "schema"


@dataclass
class TableDescription:
    description: str
    columns: dict[str, str]


def load_descriptions(path: Path) -> dict[str, TableDescription]:
    """Read a <db>.yaml file: {table: {description: str, columns: {column: str}}}."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return {table: TableDescription(entry["description"], entry["columns"]) for table, entry in data.items()}


def ddl_tables(sql_path: Path) -> dict[str, list[str]]:
    """Table name -> column names, from the CREATE TABLE statements in a .sql file."""
    tables = {}
    for statement in sqlglot.parse(sql_path.read_text(encoding="utf-8"), read="postgres"):
        if not isinstance(statement, exp.Create) or statement.args.get("kind") != "TABLE":
            continue
        schema = statement.this  # exp.Schema: the table plus its column definitions
        name = schema.this.name.lower()  # Table.name leaves out the "public." schema
        tables[name] = [col.name.lower() for col in schema.expressions if isinstance(col, exp.ColumnDef)]
    return tables

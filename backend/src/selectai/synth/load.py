"""Load PLANT_DB or QUALITY_DB into the target PostgreSQL server and give the read-only role access."""
from pathlib import Path

import psycopg
from psycopg import sql

from selectai.synth.descriptions import SCHEMA_DIR, TableDescription, ddl_tables, load_descriptions

RO_ROLE = "selectai_ro"
BLOCK_SIZE = 1 << 20  # COPY sends the CSV in 1 MiB blocks


def _conninfo(url: str) -> str:
    """The settings hold SQLAlchemy URLs (postgresql+psycopg://...); psycopg wants postgresql://..."""
    return url.replace("postgresql+psycopg://", "postgresql://", 1)


def load_database(admin_url: str, db_name: str, csv_dir: Path, ro_password: str, recreate: bool) -> None:
    """Create db_name from SCHEMA_DIR/<db_name>.sql and .yaml, load the CSVs in csv_dir, and grant read-only access.

    Without recreate, an existing database makes CREATE DATABASE fail, so nothing is overwritten by accident.
    """
    conninfo = _conninfo(admin_url)
    db, role = sql.Identifier(db_name), sql.Identifier(RO_ROLE)

    with psycopg.connect(conninfo, autocommit=True) as admin:
        if recreate:
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(db))
        admin.execute(sql.SQL("CREATE DATABASE {}").format(db))
        # Both databases share the role: they are in one PostgreSQL server.
        if not admin.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (RO_ROLE,)).fetchone():
            admin.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(role, sql.Literal(ro_password)))
        admin.execute(sql.SQL("ALTER ROLE {} SET default_transaction_read_only = on").format(role))
        admin.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(db, role))

    sql_path = SCHEMA_DIR / f"{db_name}.sql"
    with psycopg.connect(conninfo, dbname=db_name) as conn:  # one transaction, committed when the block ends
        conn.execute(sql_path.read_text(encoding="utf-8"))
        apply_descriptions(conn, load_descriptions(SCHEMA_DIR / f"{db_name}.yaml"))
        with conn.cursor() as cur:
            for table in ddl_tables(sql_path):  # the .sql file lists the tables in foreign-key order
                copy_sql = sql.SQL("COPY {} FROM STDIN WITH (FORMAT csv, HEADER true)").format(sql.Identifier(table))
                with open(csv_dir / f"{table}.csv", "rb") as f, cur.copy(copy_sql) as copy:
                    while block := f.read(BLOCK_SIZE):
                        copy.write(block)
        conn.execute("ANALYZE")
        conn.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(role))
        conn.execute(sql.SQL("GRANT SELECT ON ALL TABLES IN SCHEMA public TO {}").format(role))


def apply_descriptions(conn: psycopg.Connection, descriptions: dict[str, TableDescription]) -> None:
    """Write each table and column description as a COMMENT, where catalog tools and the agent can read it."""
    for table, desc in descriptions.items():
        conn.execute(sql.SQL("COMMENT ON TABLE {} IS {}").format(
            sql.Identifier("public", table), sql.Literal(desc.description)))
        for column, description in desc.columns.items():
            conn.execute(sql.SQL("COMMENT ON COLUMN {} IS {}").format(
                sql.Identifier("public", table, column), sql.Literal(description)))

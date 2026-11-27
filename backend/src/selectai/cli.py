"""python -m selectai <command>

  create-user --email E --name N --role admin|staff
  seed-connections
  set-scan-limit --role admin|staff --connection ID --rows N
  sync-schema --connection ID | --all
  seed-glossary
"""

import argparse
import asyncio
import getpass
import sys

from selectai.appdb.accounts import ROLES, create_user
from selectai.appdb.session import make_engine, session_factory
from selectai.catalog.glossary import GLOSSARY_PATH, seed_glossary
from selectai.catalog.sync import sync_schema
from selectai.config import get_settings
from selectai.connections.registry import get_target_url, list_connections, seed_connections, set_scan_limit


def run_in_session(work):
    """Run `await work(session)` on the app database and return its result."""

    async def main():
        engine = make_engine(get_settings().app_db_url)
        try:
            async with session_factory(engine)() as session:
                return await work(session)
        finally:
            await engine.dispose()

    # psycopg's async mode needs a selector event loop; Windows defaults to Proactor.
    return asyncio.run(main(), loop_factory=asyncio.SelectorEventLoop)


def create_user_command(args: argparse.Namespace) -> None:
    password = getpass.getpass("Password: ")
    if getpass.getpass("Password again: ") != password:
        sys.exit("error: the passwords don't match")
    user = run_in_session(lambda s: create_user(s, args.email, args.name, args.role, password))
    print(f"created {user.role} user {user.email}")


def seed_connections_command(args: argparse.Namespace) -> None:
    run_in_session(lambda s: seed_connections(s, get_settings()))
    print("seeded connections plant_db and quality_db, with access for admin and staff")


def set_scan_limit_command(args: argparse.Namespace) -> None:
    run_in_session(lambda s: set_scan_limit(s, args.role, args.connection, args.rows))
    print(f"scan limit for {args.role} on {args.connection} is now {args.rows:,} rows")


def sync_schema_command(args: argparse.Namespace) -> None:
    async def work(session):
        ids = [c.id for c in await list_connections(session)] if args.all else [args.connection]
        key = get_settings().fernet_key.get_secret_value()
        synced = []
        for conn_id in ids:
            url = await get_target_url(session, conn_id, key)
            synced.append((conn_id, await sync_schema(session, conn_id, url)))
        return synced

    synced = run_in_session(work)
    if not synced:
        sys.exit("error: no connections; run seed-connections first")
    for conn_id, tables in synced:
        print(f"synced {tables} tables from {conn_id}")


def seed_glossary_command(args: argparse.Namespace) -> None:
    rows = run_in_session(seed_glossary)
    print(f"seeded {rows} glossary meanings from {GLOSSARY_PATH.name}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m selectai")
    commands = parser.add_subparsers(dest="command", required=True)

    cmd = commands.add_parser("create-user", help="add a user; asks for the password twice")
    cmd.add_argument("--email", required=True)
    cmd.add_argument("--name", required=True)
    cmd.add_argument("--role", choices=ROLES, required=True)
    cmd.set_defaults(handler=create_user_command)

    cmd = commands.add_parser("seed-connections", help="add or update PLANT_DB and QUALITY_DB, keeping the access rules")
    cmd.set_defaults(handler=seed_connections_command)

    cmd = commands.add_parser("set-scan-limit", help="change how many rows a role may scan without a go-ahead")
    cmd.add_argument("--role", choices=ROLES, required=True)
    cmd.add_argument("--connection", required=True, help="connection id, e.g. plant_db")
    cmd.add_argument("--rows", type=int, required=True)
    cmd.set_defaults(handler=set_scan_limit_command)

    cmd = commands.add_parser("sync-schema", help="read tables, columns, keys and descriptions from a target database")
    target = cmd.add_mutually_exclusive_group(required=True)
    target.add_argument("--connection", help="connection id, e.g. plant_db")
    target.add_argument("--all", action="store_true", help="every connection")
    cmd.set_defaults(handler=sync_schema_command)

    cmd = commands.add_parser("seed-glossary", help="replace the business terms with those in glossary.yaml")
    cmd.set_defaults(handler=seed_glossary_command)

    args = parser.parse_args(argv)
    try:
        args.handler(args)
    except (ValueError, LookupError) as e:
        sys.exit(f"error: {e}")

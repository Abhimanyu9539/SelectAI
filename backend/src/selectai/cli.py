"""python -m selectai <command>

  create-user --email E --name N --role admin|staff
  seed-connections
  set-scan-limit --role admin|staff --connection ID --rows N
"""

import argparse
import asyncio
import getpass
import sys

from selectai.appdb.accounts import ROLES, create_user
from selectai.appdb.session import make_engine, session_factory
from selectai.config import get_settings
from selectai.connections.registry import seed_connections, set_scan_limit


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


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m selectai")
    commands = parser.add_subparsers(dest="command", required=True)

    cmd = commands.add_parser("create-user", help="add a user; asks for the password twice")
    cmd.add_argument("--email", required=True)
    cmd.add_argument("--name", required=True)
    cmd.add_argument("--role", choices=ROLES, required=True)
    cmd.set_defaults(handler=create_user_command)

    cmd = commands.add_parser("seed-connections", help="add or update PLANT_DB and QUALITY_DB and their access rows")
    cmd.set_defaults(handler=seed_connections_command)

    cmd = commands.add_parser("set-scan-limit", help="change how many rows a role may scan without a go-ahead")
    cmd.add_argument("--role", choices=ROLES, required=True)
    cmd.add_argument("--connection", required=True, help="connection id, e.g. plant_db")
    cmd.add_argument("--rows", type=int, required=True)
    cmd.set_defaults(handler=set_scan_limit_command)

    args = parser.parse_args(argv)
    try:
        args.handler(args)
    except (ValueError, LookupError) as e:
        sys.exit(f"error: {e}")

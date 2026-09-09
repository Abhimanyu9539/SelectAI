"""python -m selectai create-user --email E --name N --role admin|staff"""

import argparse
import asyncio
import getpass
import sys

from selectai.appdb.accounts import ROLES, create_user
from selectai.appdb.models import User
from selectai.appdb.session import make_engine, session_factory
from selectai.config import get_settings


def run(coro):
    # psycopg's async mode needs a selector event loop; Windows defaults to Proactor.
    return asyncio.run(coro, loop_factory=asyncio.SelectorEventLoop)


async def _create_user(email: str, name: str, role: str, password: str) -> User:
    engine = make_engine(get_settings().app_db_url)
    try:
        async with session_factory(engine)() as session:
            return await create_user(session, email, name, role, password)
    finally:
        await engine.dispose()


def create_user_command(args: argparse.Namespace) -> None:
    password = getpass.getpass("Password: ")
    if getpass.getpass("Password again: ") != password:
        sys.exit("error: the passwords don't match")
    user = run(_create_user(args.email, args.name, args.role, password))
    print(f"created {user.role} user {user.email}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m selectai")
    commands = parser.add_subparsers(dest="command", required=True)

    cmd = commands.add_parser("create-user", help="add a user; asks for the password twice")
    cmd.add_argument("--email", required=True)
    cmd.add_argument("--name", required=True)
    cmd.add_argument("--role", choices=ROLES, required=True)
    cmd.set_defaults(handler=create_user_command)

    args = parser.parse_args(argv)
    try:
        args.handler(args)
    except ValueError as e:
        sys.exit(f"error: {e}")

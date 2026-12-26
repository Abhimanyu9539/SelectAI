"""The two temporary accounts of the demo recording, on the development app's database.

    cd backend
    python ../showcase/recording/demo_data.py setup    # makes both accounts; needs DEMO_PASSWORD
    python ../showcase/recording/demo_data.py password # a new DEMO_PASSWORD for both, keeping what they made
    python ../showcase/recording/demo_data.py ask-again # forgets their go-aheads, so a large query stops again
    python ../showcase/recording/demo_data.py usage    # dollars billed on the OpenRouter key so far
    python ../showcase/recording/demo_data.py clean    # deletes both, with everything they made

The admin's scan limit is lowered on that account only, so that one question needs a go-ahead.
"""

import argparse
import asyncio
import os
import ssl
import sys

import httpx
from sqlalchemy import delete, or_, select

from selectai.appdb.accounts import create_user, set_password
from selectai.appdb.models import (
    Approval,
    Conversation,
    Dashboard,
    QueryRun,
    SavedQuery,
    User,
    VerifiedExample,
)
from selectai.appdb.session import make_engine, session_factory
from selectai.config import get_settings
from selectai.connections.registry import AccessIn, upsert_access

ADMIN = ("admin@demo.test", "Admin", "admin")
STAFF = ("abhimanyu@demo.test", "Abhimanyu Dasarwar", "staff")
ADMIN_SCAN_LIMIT = 100_000


async def ask_again(session) -> None:
    users = select(User.id).where(User.email.in_([ADMIN[0], STAFF[0]]))
    await session.execute(delete(Approval).where(Approval.user_id.in_(users)))
    await session.commit()


async def clean(session) -> None:
    """Delete the two accounts and what they made. What isn't listed goes with it (ON DELETE CASCADE)."""
    users = select(User.id).where(User.email.in_([ADMIN[0], STAFF[0]]))
    for model, mine in [
        (VerifiedExample, VerifiedExample.approved_by.in_(users)),
        (Approval, or_(Approval.user_id.in_(users), Approval.approved_by.in_(users))),
        (QueryRun, QueryRun.user_id.in_(users)),
        (Dashboard, Dashboard.owner_id.in_(users)),
        (SavedQuery, SavedQuery.owner_id.in_(users)),
        (Conversation, Conversation.user_id.in_(users)),
        (User, User.id.in_(users)),
    ]:
        done = await session.execute(
            delete(model).where(mine).execution_options(synchronize_session=False)
        )
        print(f"deleted {done.rowcount} {model.__tablename__}")
    await session.commit()


def demo_password() -> str:
    return os.environ.get("DEMO_PASSWORD") or sys.exit(
        "Set DEMO_PASSWORD in the environment."
    )


async def new_password(session) -> None:
    users = select(User.id).where(User.email.in_([ADMIN[0], STAFF[0]]))
    for user_id in (await session.scalars(users)).all():
        await set_password(session, user_id, demo_password())


async def setup(session) -> None:
    password = demo_password()
    await clean(session)
    admin = await create_user(session, *ADMIN, password)
    await create_user(session, *STAFF, password)
    rule = AccessIn(
        connection_id="plant_db",
        user_id=admin.id,
        allowed_tables=None,
        denied_columns=[],
        scan_limit=ADMIN_SCAN_LIMIT,
    )
    await upsert_access(session, rule)
    print("made both accounts")


def usage() -> None:
    settings = get_settings()
    key = settings.openrouter_api_key.get_secret_value()
    r = httpx.get(
        f"{settings.openrouter_base_url}/v1/key",
        headers={"Authorization": f"Bearer {key}"},
        # The system's certificates: an antivirus that scans HTTPS has its own one there.
        verify=ssl.create_default_context(),
    )
    r.raise_for_status()
    print(f"billed so far: ${r.json()['data']['usage']:.3f}")


async def on_app_db(work) -> None:
    engine = make_engine(get_settings().app_db_url)
    try:
        async with session_factory(engine)() as session:
            await work(session)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", choices=["setup", "password", "ask-again", "usage", "clean"])
    command = parser.parse_args().command
    if command == "usage":
        usage()
    else:
        # psycopg's async mode needs a selector event loop; Windows defaults to Proactor.
        work = {
            "setup": setup,
            "password": new_password,
            "ask-again": ask_again,
            "clean": clean,
        }[command]
        asyncio.run(on_app_db(work), loop_factory=asyncio.SelectorEventLoop)

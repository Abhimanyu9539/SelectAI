from argparse import Namespace
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from selectai.appdb.models import (
    Connection,
    ConnectionAccess,
    Conversation,
    Feedback,
    User,
)

pytestmark = pytest.mark.integration

MIGRATIONS = Path(__file__).resolve().parents[2] / "migrations"
NEW_TABLES = {"user_scan_limits", "saved_queries", "feedback", "verified_examples"}


async def add_user_and_connection(db) -> tuple[User, Connection]:
    user = User(email="staff@local.test", name="Staff", password_hash="x", role="staff")
    connection = Connection(
        id="plant_db",
        name="PLANT_DB",
        engine="postgresql",
        dialect="postgres",
        encrypted_url="x",
    )
    db.add_all([user, connection])
    await db.flush()
    return user, connection


def migrate_fresh(url: str, revision: str) -> None:
    """Empty the database and migrate it to `revision`, as the app_db fixture does for head."""
    engine = create_engine(url)
    try:
        with engine.begin() as conn:
            conn.execute(text("DROP SCHEMA public CASCADE"))
            conn.execute(text("CREATE SCHEMA public"))
    finally:
        engine.dispose()
    command.upgrade(alembic_config(url), revision)


def alembic_config(url: str) -> Config:
    cfg = Config(cmd_opts=Namespace(x=[f"url={url}"]))
    cfg.set_main_option("script_location", str(MIGRATIONS))
    return cfg


async def test_new_tables_exist(db):
    conn = await db.connection()
    names = await conn.run_sync(lambda sync_conn: inspect(sync_conn).get_table_names())
    assert NEW_TABLES <= set(names)


@pytest.mark.parametrize(
    "role, for_user", [(None, False), ("staff", True)], ids=["neither", "both"]
)
async def test_access_row_names_a_role_or_a_user(db, role, for_user):
    user, connection = await add_user_and_connection(db)
    db.add(
        ConnectionAccess(
            role=role,
            user_id=user.id if for_user else None,
            connection_id=connection.id,
            scan_limit=1_000_000,
        )
    )
    with pytest.raises(IntegrityError):
        await db.flush()


async def test_access_row_for_one_user(db):
    user, connection = await add_user_and_connection(db)
    db.add(
        ConnectionAccess(
            role=None,
            user_id=user.id,
            connection_id=connection.id,
            scan_limit=1_000_000,
        )
    )
    await db.flush()


async def test_one_feedback_per_turn_and_user(db):
    user, connection = await add_user_and_connection(db)
    conversation = Conversation(
        user_id=user.id, connection_id=connection.id, status="answered", turn=1
    )
    db.add(conversation)
    await db.flush()
    db.add_all(
        [
            Feedback(
                conversation_id=conversation.id, turn=1, user_id=user.id, rating="up"
            ),
            Feedback(
                conversation_id=conversation.id, turn=1, user_id=user.id, rating="down"
            ),
        ]
    )
    with pytest.raises(IntegrityError):
        await db.flush()


async def test_share_token_unique(db):
    user, connection = await add_user_and_connection(db)
    db.add_all(
        [
            Conversation(
                user_id=user.id,
                connection_id=connection.id,
                status="answered",
                turn=1,
                share_token="tok",
            )
            for _ in range(2)
        ]
    )
    with pytest.raises(IntegrityError):
        await db.flush()


def test_upgrade_from_0001_keeps_data(app_db):
    migrate_fresh(app_db, "0001")
    engine = create_engine(app_db)
    try:
        with engine.begin() as conn:
            user_id = conn.execute(
                text(
                    "INSERT INTO users (email, name, password_hash, role) "
                    "VALUES ('staff@local.test', 'Staff', 'x', 'staff') RETURNING id"
                )
            ).scalar_one()
            conn.execute(
                text(
                    "INSERT INTO connections (id, name, engine, dialect, encrypted_url) "
                    "VALUES ('plant_db', 'PLANT_DB', 'postgresql', 'postgres', 'x')"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO connection_access (role, connection_id, scan_limit) VALUES ('staff', 'plant_db', 1000000)"
                )
            )

        command.upgrade(alembic_config(app_db), "head")

        with engine.connect() as conn:
            is_active = conn.execute(
                text("SELECT is_active FROM users WHERE id = :id"), {"id": user_id}
            ).scalar_one()
            assert is_active is True
            access = conn.execute(
                text("SELECT role, connection_id, user_id FROM connection_access")
            ).all()
            assert access == [("staff", "plant_db", None)]
    finally:
        engine.dispose()
        # Leave the database as the app_db fixture made it.
        migrate_fresh(app_db, "head")

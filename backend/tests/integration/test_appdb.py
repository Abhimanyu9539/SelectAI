import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

from selectai.appdb.models import Connection, Conversation, Message, User

pytestmark = pytest.mark.integration

TABLES = {
    "users", "connections", "connection_access", "schema_tables", "schema_columns", "glossary_terms",
    "conversations", "messages", "agent_steps", "query_runs", "approvals",
}


async def add_conversation(db, status: str) -> Conversation:
    user = User(email="staff@local.test", name="Staff", password_hash="x", role="staff")
    connection = Connection(id="plant_db", name="PLANT_DB", engine="postgresql", dialect="postgres",
                            encrypted_url="x")
    db.add_all([user, connection])
    await db.flush()
    conversation = Conversation(user_id=user.id, connection_id=connection.id, status=status, turn=1)
    db.add(conversation)
    await db.flush()
    return conversation


async def test_tables_exist(db):
    conn = await db.connection()
    names = await conn.run_sync(lambda sync_conn: inspect(sync_conn).get_table_names())
    assert TABLES <= set(names)


async def test_status_check(db):
    with pytest.raises(IntegrityError):
        await add_conversation(db, status="bogus")


async def test_message_position_unique(db):
    conversation = await add_conversation(db, status="running")
    content = [{"type": "text", "text": "Which mill lost the most time?"}]
    db.add_all([
        Message(conversation_id=conversation.id, position=1, role="user", content=content),
        Message(conversation_id=conversation.id, position=1, role="user", content=content),
    ])
    with pytest.raises(IntegrityError):
        await db.flush()

"""The nightly purge: conversations and query runs past the retention window go; approvals stay."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select

from selectai.appdb.models import Approval, Conversation, Message, QueryRun, User
from selectai.config import get_settings
from selectai.connections.registry import seed_connections
from selectai.worker.purge import purge_expired

pytestmark = pytest.mark.integration

NOW = datetime.now(UTC)


def days_ago(n: int) -> datetime:
    return NOW - timedelta(days=n)


async def count(db, model, *where) -> int:
    return await db.scalar(select(func.count()).select_from(model).where(*where))


@pytest.fixture
async def data(db):
    """A 31-day-old conversation with 2 messages, a 29-day-old one, query runs of 31 and 1 days, a 60-day approval."""
    await seed_connections(db, get_settings())
    user = User(email="purge@local.test", name="Purge", password_hash="x", role="staff")
    db.add(user)
    await db.flush()

    def conversation(age: int) -> Conversation:
        return Conversation(user_id=user.id, connection_id="plant_db", status="answered", turn=1,
                            created_at=days_ago(age), updated_at=days_ago(age))

    old, recent = conversation(31), conversation(29)
    db.add_all([old, recent])
    await db.flush()
    db.add_all([Message(conversation_id=old.id, position=i, role="user", content="hi") for i in range(2)])

    def run(age: int) -> QueryRun:
        return QueryRun(user_id=user.id, connection_id="plant_db", sql="SELECT 1", sql_hash="h",
                        status="ok", created_at=days_ago(age))

    old_run, recent_run = run(31), run(1)
    approval = Approval(sql_hash="h", user_id=user.id, connection_id="plant_db", approved_by=user.id,
                        created_at=days_ago(60))
    db.add_all([old_run, recent_run, approval])
    await db.commit()
    return {"old": old.id, "recent": recent.id, "old_run": old_run.id, "recent_run": recent_run.id,
            "approval": approval.id}


async def test_purge_deletes_only_what_is_past_retention(db, data):
    counts = await purge_expired(db, NOW, 30)

    assert counts == {"conversations": 1, "query_runs": 1}
    assert await count(db, Conversation, Conversation.id == data["old"]) == 0
    assert await count(db, Message, Message.conversation_id == data["old"]) == 0
    assert await count(db, Conversation, Conversation.id == data["recent"]) == 1
    assert await count(db, QueryRun, QueryRun.id == data["old_run"]) == 0
    assert await count(db, QueryRun, QueryRun.id == data["recent_run"]) == 1
    assert await count(db, Approval, Approval.id == data["approval"]) == 1


async def test_purge_twice_deletes_nothing_the_second_time(db, data):
    await purge_expired(db, NOW, 30)
    assert await purge_expired(db, NOW, 30) == {"conversations": 0, "query_runs": 0}


async def test_purge_uses_the_retention_days_given(db, data):
    # With a 60-day window, nothing in the fixture is old enough.
    assert await purge_expired(db, NOW, 60) == {"conversations": 0, "query_runs": 0}
    assert await count(db, Conversation) == 2


async def test_purge_is_committed(db, data):
    """The purge task runs it in its own session, so the deletes must be committed, not left in a transaction."""
    await purge_expired(db, NOW, 30)
    await db.rollback()
    assert await count(db, Conversation) == 1

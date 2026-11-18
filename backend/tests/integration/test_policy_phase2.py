"""Access per user and each user's own scan limit, read fresh for every request (Review Focus 4)."""

import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import delete, select, update

from selectai.api.deps import CurrentUser, build_tool_context
from selectai.appdb.models import ConnectionAccess, User
from selectai.appdb.session import session_factory
from selectai.config import get_settings
from selectai.connections.registry import (
    NoAccess,
    get_ceiling,
    get_policy,
    seed_connections,
    set_scan_limit,
    set_user_scan_limit,
)
from selectai.query.service import QueryService
from tests.fakes import FakeAnthropic
from tests.fixtures.agent import NO_RESULT_ANSWER, answer_msg
from tests.fixtures.api import STAFF, login, start, wait_for

pytestmark = pytest.mark.integration


async def user_id(db, email=STAFF) -> uuid.UUID:
    return await db.scalar(select(User.id).where(User.email == email))


async def restrict_staff(db, connection_id: str, allowed_tables: list[str]) -> None:
    await db.execute(
        update(ConnectionAccess)
        .where(ConnectionAccess.role == "staff", ConnectionAccess.connection_id == connection_id)
        .values(allowed_tables=allowed_tables)
    )
    await db.commit()


async def remove_staff_row(db, connection_id: str) -> None:
    await db.execute(
        delete(ConnectionAccess).where(
            ConnectionAccess.role == "staff", ConnectionAccess.connection_id == connection_id
        )
    )
    await db.commit()


def tables_block(request: dict) -> str:
    """The system block that lists the tables the model may use."""
    return request["system"][1]["text"]


async def test_a_users_own_row_wins_over_the_role_row(db):
    await seed_connections(db, get_settings())  # the role rows allow every table
    me, someone_else = uuid.uuid4(), uuid.uuid4()
    db.add(User(id=me, email="me@local.test", name="Me", password_hash="x", role="staff"))
    await db.flush()
    db.add(ConnectionAccess(user_id=me, connection_id="plant_db", allowed_tables=["mills"], scan_limit=5_000_000))
    await db.commit()

    assert (await get_policy(db, me, "staff", "plant_db")).allowed_tables == frozenset({"mills"})
    assert (await get_policy(db, someone_else, "staff", "plant_db")).allowed_tables is None


async def test_the_users_own_limit_applies_up_to_the_ceiling(db):
    await seed_connections(db, get_settings())
    me = uuid.uuid4()
    db.add(User(id=me, email="me@local.test", name="Me", password_hash="x", role="staff"))
    await db.commit()
    await set_scan_limit(db, "staff", "plant_db", 5_000_000)
    await set_user_scan_limit(db, me, "plant_db", 1_000_000)

    assert (await get_policy(db, me, "staff", "plant_db")).scan_limit == 1_000_000
    assert await get_ceiling(db, me, "staff", "plant_db") == 5_000_000

    await set_scan_limit(db, "staff", "plant_db", 500_000)
    assert (await get_policy(db, me, "staff", "plant_db")).scan_limit == 500_000

    await set_scan_limit(db, "staff", "plant_db", 5_000_000)
    await set_user_scan_limit(db, me, "plant_db", None)
    assert (await get_policy(db, me, "staff", "plant_db")).scan_limit == 5_000_000


async def test_no_row_at_all_raises_no_access(db):
    await seed_connections(db, get_settings())
    await remove_staff_row(db, "plant_db")

    with pytest.raises(NoAccess):
        await get_policy(db, uuid.uuid4(), "staff", "plant_db")
    with pytest.raises(NoAccess):
        await get_ceiling(db, uuid.uuid4(), "staff", "plant_db")


async def test_a_restricted_role_still_lists_the_connection(api, db, setup):
    await restrict_staff(db, "plant_db", ["mills"])
    http = await api()
    await login(http, STAFF)

    r = await http.get("/connections")

    assert [(c["id"], c["table_count"]) for c in r.json()] == [("plant_db", 1), ("quality_db", 0)]


async def test_a_follow_up_in_an_older_conversation_loses_a_removed_table(api, db, setup):
    client = FakeAnthropic([answer_msg(NO_RESULT_ANSWER), answer_msg(NO_RESULT_ANSWER)])
    http = await api(client)
    await login(http, STAFF)
    cid = await start(http)
    await wait_for(http, cid, "answered")
    assert "- coils (" in tables_block(client.requests[0])

    await restrict_staff(db, "plant_db", ["mills"])
    r = await http.post(f"/conversations/{cid}/messages", json={"question": "And by coil?"})
    assert r.status_code == 202
    await wait_for(http, cid, "answered")

    follow_up = tables_block(client.requests[-1])
    assert "- coils (" not in follow_up
    assert "- mills (" in follow_up


async def test_a_restricted_role_cant_query_a_removed_table(db, setup):
    await restrict_staff(db, "plant_db", ["mills"])
    staff = await db.get(User, await user_id(db))
    user = CurrentUser(id=staff.id, email=staff.email, name=staff.name, role="staff")
    sf = session_factory(db.bind)
    # check() rejects before it would store a result or dispatch a query, so neither is needed.
    app_state = SimpleNamespace(session_factory=sf, query_service=QueryService(sf, None, get_settings(), None))

    tctx = await build_tool_context(app_state, user, "plant_db", None)
    out = await tctx.service.check(tctx.query, "SELECT coil_number FROM coils")

    assert out.status == "rejected"
    assert "Table 'coils' isn't available" in out.reason


async def test_without_a_role_row_the_connection_is_hidden_and_closed(api, db, setup):
    await remove_staff_row(db, "quality_db")
    http = await api()
    await login(http, STAFF)

    listed = await http.get("/connections")
    r = await http.post("/conversations", json={"question": "How many defects?", "connection_id": "quality_db"})

    assert [c["id"] for c in listed.json()] == ["plant_db"]
    assert r.status_code == 403
    assert r.json() == {"detail": "You don't have access to this database."}

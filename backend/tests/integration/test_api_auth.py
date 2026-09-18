"""The API app: sign-in with the session cookie, startup recovery, and the tool context it builds for a turn."""

import asyncio
import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import delete

from selectai.agent.store import ConversationStore
from selectai.api.deps import CurrentUser, build_tool_context
from selectai.appdb.accounts import create_user
from selectai.appdb.models import User
from selectai.appdb.session import session_factory
from selectai.auth.sessions import make_session_token
from selectai.config import get_settings
from selectai.connections.registry import seed_connections, set_scan_limit

pytestmark = pytest.mark.integration

PASSWORD = "correct-horse-battery"
COOKIE = "selectai_session"


@pytest.fixture
async def admin(db) -> User:
    return await create_user(db, "admin@local.test", "Admin", "admin", PASSWORD)


@pytest.fixture
async def staff(db) -> User:
    return await create_user(db, "staff@local.test", "Staff", "staff", PASSWORD)


def secret() -> str:
    return get_settings().session_secret.get_secret_value()


async def login(http, email="admin@local.test", password=PASSWORD):
    return await http.post("/auth/login", json={"email": email, "password": password})


async def test_a_wrong_password_gives_401(api, admin):
    http = await api()

    r = await login(http, password="not-the-password")

    assert r.status_code == 401
    assert r.json() == {"detail": "Wrong email or password."}
    assert COOKIE not in r.headers.get("set-cookie", "")


async def test_an_unknown_email_gives_the_same_401(api, admin):
    http = await api()

    r = await login(http, email="nobody@local.test")

    assert r.status_code == 401
    assert r.json() == {"detail": "Wrong email or password."}


async def test_a_correct_login_returns_the_user_and_an_http_only_cookie(api, admin):
    http = await api()

    r = await login(http, email="  Admin@Local.Test ")

    assert r.status_code == 200
    assert r.json() == {
        "id": str(admin.id),
        "email": "admin@local.test",
        "name": "Admin",
        "role": "admin",
    }
    cookie = r.headers["set-cookie"]
    assert cookie.startswith(f"{COOKIE}=")
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie
    assert "Path=/" in cookie
    assert f"Max-Age={get_settings().session_max_age_s}" in cookie


async def test_me_with_the_cookie_returns_the_role(api, staff):
    http = await api()
    await login(http, email="staff@local.test")

    r = await http.get("/auth/me")

    assert r.status_code == 200
    assert r.json()["role"] == "staff"
    assert r.json()["email"] == "staff@local.test"


async def test_me_without_a_cookie_gives_401(api, admin):
    http = await api()

    r = await http.get("/auth/me")

    assert r.status_code == 401


async def test_after_logout_me_gives_401(api, admin):
    http = await api()
    await login(http)

    r = await http.post("/auth/logout")

    assert r.status_code == 204
    assert r.headers["set-cookie"].startswith(f"{COOKIE}=")
    assert "Max-Age=0" in r.headers["set-cookie"]
    assert (await http.get("/auth/me")).status_code == 401


async def test_a_tampered_cookie_gives_401(api, admin, staff):
    http = await api()
    # The staff user's token with the admin's id swapped in, keeping the staff token's signature.
    staff_token = make_session_token(staff.id, secret())
    admin_payload = make_session_token(admin.id, secret()).split(".")[0]
    tampered = ".".join([admin_payload, *staff_token.split(".")[1:]])

    r = await http.get("/auth/me", headers={"Cookie": f"{COOKIE}={tampered}"})

    assert r.status_code == 401


async def test_a_cookie_signed_with_another_secret_gives_401(api, admin):
    http = await api()
    forged = make_session_token(admin.id, "not-the-session-secret")

    r = await http.get("/auth/me", headers={"Cookie": f"{COOKIE}={forged}"})

    assert r.status_code == 401


async def test_an_expired_cookie_gives_401(api, admin):
    http = await api(session_max_age_s=0)
    token = make_session_token(admin.id, secret())
    await asyncio.sleep(1.1)

    r = await http.get("/auth/me", headers={"Cookie": f"{COOKIE}={token}"})

    assert r.status_code == 401


async def test_a_deleted_user_gives_401(api, db, admin):
    http = await api()
    await login(http)
    await db.execute(delete(User).where(User.id == admin.id))
    await db.commit()

    r = await http.get("/auth/me")

    assert r.status_code == 401


async def test_startup_fails_conversations_left_running(api, db, admin):
    await seed_connections(db, get_settings())
    store = ConversationStore(session_factory(db.bind))
    cid = await store.create(admin.id, "plant_db", "Which mill had the most downtime?")

    await api()

    row = await store.get(cid)
    assert row.status == "failed"
    assert row.error == "Select AI restarted while answering. Ask again."


async def test_build_tool_context_uses_the_role_policy(db, staff):
    await seed_connections(db, get_settings())
    await set_scan_limit(db, "staff", "plant_db", 50_000)
    app_state = SimpleNamespace(
        session_factory=session_factory(db.bind), query_service=object()
    )
    user = CurrentUser(id=staff.id, email=staff.email, name=staff.name, role="staff")
    cid = uuid.uuid4()

    tctx = await build_tool_context(app_state, user, "plant_db", cid)

    ctx = tctx.query
    assert (ctx.user_id, ctx.role, ctx.conversation_id) == (staff.id, "staff", cid)
    assert ctx.connection.id == "plant_db"
    assert ctx.catalog.connection.id == "plant_db"
    assert ctx.policy.scan_limit == 50_000
    assert tctx.service is app_state.query_service

"""Admins manage users; staff can't, and nobody can leave Select AI without an active admin (Review Focus 3)."""

import uuid

import pytest

from selectai.appdb.accounts import create_user
from selectai.appdb.models import User
from tests.fixtures.api import ADMIN, OTHER, PASSWORD, STAFF, login

pytestmark = pytest.mark.integration

NEW_PASSWORD = "new-horse-battery-staple"
LAST_ADMIN = {"detail": "Select AI needs at least one active admin."}


@pytest.fixture
async def users(db) -> dict[str, User]:
    """One admin and one staff user."""
    return {
        "admin": await create_user(db, ADMIN, "Admin", "admin", PASSWORD),
        "staff": await create_user(db, STAFF, "Staff", "staff", PASSWORD),
    }


async def sign_in(http, email: str, password: str):
    """Like `login`, without asserting that it worked."""
    return await http.post("/auth/login", json={"email": email, "password": password})


async def as_admin(api):
    http = await api()
    await login(http, ADMIN)
    return http


async def test_users_are_listed_by_email(api, users):
    http = await as_admin(api)

    r = await http.get("/users")

    assert r.status_code == 200
    assert [u["email"] for u in r.json()] == [ADMIN, STAFF]
    assert set(r.json()[0]) == {"id", "email", "name", "role", "is_active", "created_at"}


async def test_an_admin_creates_a_staff_user_who_can_sign_in(api, users):
    http = await as_admin(api)

    r = await http.post(
        "/users", json={"email": "New@Local.test", "name": "New", "role": "staff", "password": PASSWORD}
    )

    assert r.status_code == 201
    assert {k: r.json()[k] for k in ("email", "name", "role", "is_active")} == {
        "email": "new@local.test",
        "name": "New",
        "role": "staff",
        "is_active": True,
    }
    assert (await login(await api(), "new@local.test")).status_code == 200


async def test_a_duplicate_email_gives_409(api, users):
    http = await as_admin(api)

    r = await http.post("/users", json={"email": STAFF.upper(), "name": "Again", "role": "staff", "password": PASSWORD})

    assert r.status_code == 409


@pytest.mark.parametrize("role, password", [("owner", PASSWORD), ("staff", "nine char")], ids=["role", "password"])
async def test_a_bad_role_or_password_gives_422(api, users, role, password):
    http = await as_admin(api)

    r = await http.post("/users", json={"email": "new@local.test", "name": "New", "role": role, "password": password})

    assert r.status_code == 422


@pytest.mark.parametrize("change", [{"role": "staff"}, {"is_active": False}], ids=["demote", "disable"])
async def test_the_only_admin_cant_demote_or_disable_themselves(api, users, change):
    http = await as_admin(api)

    r = await http.patch(f"/users/{users['admin'].id}", json=change)

    assert r.status_code == 409
    assert r.json() == LAST_ADMIN
    assert (await http.get("/auth/me")).json()["role"] == "admin"


async def test_with_two_admins_one_can_be_demoted(api, db, users):
    other = await create_user(db, OTHER, "Other", "admin", PASSWORD)
    http = await as_admin(api)

    r = await http.patch(f"/users/{other.id}", json={"role": "staff"})

    assert r.status_code == 200
    assert r.json()["role"] == "staff"
    assert r.json()["is_active"] is True


async def test_an_admin_disables_a_staff_user(api, users):
    http = await as_admin(api)

    r = await http.patch(f"/users/{users['staff'].id}", json={"is_active": False})

    assert r.status_code == 200
    assert r.json()["is_active"] is False
    assert (await sign_in(await api(), STAFF, PASSWORD)).status_code == 401


async def test_an_unknown_user_gives_404(api, users):
    http = await as_admin(api)

    r = await http.patch(f"/users/{uuid.uuid4()}", json={"name": "Nobody"})

    assert r.status_code == 404
    assert r.json() == {"detail": "User not found."}


async def test_a_password_reset_lets_the_user_sign_in_with_the_new_password(api, users):
    http = await as_admin(api)

    r = await http.post(f"/users/{users['staff'].id}/password", json={"password": NEW_PASSWORD})

    assert r.status_code == 204
    staff_http = await api()
    assert (await sign_in(staff_http, STAFF, PASSWORD)).status_code == 401
    assert (await sign_in(staff_http, STAFF, NEW_PASSWORD)).status_code == 200


async def test_staff_get_403_on_every_users_endpoint(api, users):
    http = await api()
    await login(http, STAFF)
    admin_id = users["admin"].id
    calls = [
        ("GET", "/users", None),
        ("POST", "/users", {"email": "new@local.test", "name": "New", "role": "admin", "password": PASSWORD}),
        ("PATCH", f"/users/{admin_id}", {"role": "staff"}),
        ("POST", f"/users/{admin_id}/password", {"password": NEW_PASSWORD}),
    ]

    for method, path, body in calls:
        r = await http.request(method, path, json=body)
        assert (method, path, r.status_code, r.json()) == (method, path, 403, {"detail": "Only admins can do this."})

"""Disabled users are signed out at once, and users change their own password (Review Focus 3)."""

import pytest
from sqlalchemy import update

from selectai.appdb.accounts import create_user
from selectai.appdb.models import User

pytestmark = pytest.mark.integration

PASSWORD = "correct-horse-battery"
NEW_PASSWORD = "new-horse-battery-staple"


@pytest.fixture
async def staff(db) -> User:
    return await create_user(db, "staff@local.test", "Staff", "staff", PASSWORD)


async def login(http, password=PASSWORD):
    return await http.post(
        "/auth/login", json={"email": "staff@local.test", "password": password}
    )


async def change_password(http, current: str, new: str):
    return await http.post(
        "/auth/password", json={"current_password": current, "new_password": new}
    )


async def disable(db, user: User) -> None:
    await db.execute(update(User).where(User.id == user.id).values(is_active=False))
    await db.commit()


async def test_a_disabled_user_cannot_sign_in(api, db, staff):
    http = await api()
    await disable(db, staff)

    r = await login(http)

    assert r.status_code == 401
    assert r.json() == {"detail": "Wrong email or password."}


async def test_a_disabled_users_existing_session_stops_working(api, db, staff):
    http = await api()
    assert (await login(http)).status_code == 200
    await disable(db, staff)

    r = await http.get("/auth/me")

    assert r.status_code == 401


async def test_changing_your_password(api, staff):
    http = await api()
    await login(http)

    r = await change_password(http, PASSWORD, NEW_PASSWORD)

    assert r.status_code == 204
    assert (await login(http, PASSWORD)).status_code == 401
    assert (await login(http, NEW_PASSWORD)).status_code == 200


async def test_a_wrong_current_password_gives_400(api, staff):
    http = await api()
    await login(http)

    r = await change_password(http, "not-the-password", NEW_PASSWORD)

    assert r.status_code == 400
    assert r.json() == {"detail": "Your current password is wrong."}
    assert (await login(http, PASSWORD)).status_code == 200


async def test_a_short_new_password_gives_422(api, staff):
    http = await api()
    await login(http)

    r = await change_password(http, PASSWORD, "nine char")

    assert r.status_code == 422
    assert r.json() == {"detail": "Use at least 10 characters."}
    assert (await login(http, PASSWORD)).status_code == 200

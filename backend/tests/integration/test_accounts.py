import pytest

from selectai.appdb.accounts import authenticate, create_user

pytestmark = pytest.mark.integration

PASSWORD = "ten chars!"  # exactly the 10-character minimum


async def test_create_user_rejects_unknown_role(db):
    with pytest.raises(ValueError):
        await create_user(db, "owner@local.test", "Owner", "owner", PASSWORD)


async def test_create_user_rejects_short_password(db):
    with pytest.raises(ValueError):
        await create_user(db, "staff@local.test", "Staff", "staff", "nine char")


async def test_create_user_rejects_duplicate_email_in_other_case(db):
    await create_user(db, "Ann@Local.test", "Ann", "staff", PASSWORD)
    with pytest.raises(ValueError):
        await create_user(db, "ann@local.TEST", "Ann again", "admin", PASSWORD)


async def test_authenticate_with_mixed_case_email(db):
    user = await create_user(db, "Ann@Local.test", "Ann", "staff", PASSWORD)
    assert user.email == "ann@local.test"
    found = await authenticate(db, "ANN@local.Test", PASSWORD)
    assert found is not None and found.id == user.id


async def test_authenticate_wrong_password_or_unknown_email_gives_none(db):
    await create_user(db, "ann@local.test", "Ann", "staff", PASSWORD)
    assert await authenticate(db, "ann@local.test", "wrong password") is None
    assert await authenticate(db, "nobody@local.test", PASSWORD) is None

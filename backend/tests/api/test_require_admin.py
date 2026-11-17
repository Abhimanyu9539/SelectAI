import uuid

import pytest
from fastapi import HTTPException

from selectai.api.deps import CurrentUser, require_admin


def user(role: str) -> CurrentUser:
    return CurrentUser(
        id=uuid.uuid4(), email=f"{role}@local.test", name=role.title(), role=role
    )


def test_require_admin_refuses_staff():
    with pytest.raises(HTTPException) as e:
        require_admin(user("staff"))

    assert e.value.status_code == 403
    assert e.value.detail == "Only admins can do this."


def test_require_admin_returns_an_admin():
    admin = user("admin")

    assert require_admin(admin) is admin

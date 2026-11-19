"""Admins set access per role or per user; staff can't, and a change reaches the next query (Review Focus 3, 4)."""

import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from selectai.api.deps import CurrentUser, build_tool_context
from selectai.appdb.models import User
from selectai.appdb.session import session_factory
from selectai.config import get_settings
from selectai.query.service import QueryService
from tests.fixtures.api import ADMIN, STAFF, login

pytestmark = pytest.mark.integration

ROLE_ROW_KEPT = {"detail": "Role rows can't be deleted; restrict them instead."}


def staff_row(**fields) -> dict:
    return {
        "connection_id": "plant_db",
        "role": "staff",
        "allowed_tables": None,
        "denied_columns": [],
        "scan_limit": 50_000,
        **fields,
    }


async def as_admin(api):
    http = await api()
    await login(http, ADMIN)
    return http


async def staff_id(db) -> uuid.UUID:
    return await db.scalar(select(User.id).where(User.email == STAFF))


async def test_a_role_row_is_saved_and_listed(api, setup):
    http = await as_admin(api)

    r = await http.put("/access", json=staff_row(allowed_tables=["mills", "coils"], denied_columns=["coils.weight_t"]))

    assert r.status_code == 200
    listed = (await http.get("/access", params={"connection_id": "plant_db"})).json()
    staff = next(row for row in listed if row["role"] == "staff")
    assert staff == {
        "id": r.json()["id"],
        "connection_id": "plant_db",
        "role": "staff",
        "user_id": None,
        "user_email": None,
        "allowed_tables": ["mills", "coils"],
        "denied_columns": ["coils.weight_t"],
        "scan_limit": 50_000,
    }
    assert [row["role"] for row in listed] == ["admin", "staff"]


async def test_unknown_names_give_422_naming_them(api, setup):
    http = await as_admin(api)

    r = await http.put("/access", json=staff_row(allowed_tables=["mills", "coilz"], denied_columns=["coils.wieght_t"]))

    assert r.status_code == 422
    assert r.json() == {"detail": "Not in this database: coilz, coils.wieght_t"}


@pytest.mark.parametrize(
    "fields",
    [{"scan_limit": 999}, {"scan_limit": 1_000_000_001}, {"user_id": str(uuid.uuid4())}, {"role": None}],
    ids=["limit-too-low", "limit-too-high", "role-and-user", "neither"],
)
async def test_a_bad_row_gives_422(api, setup, fields):
    http = await as_admin(api)

    r = await http.put("/access", json=staff_row(**fields))

    assert r.status_code == 422


async def test_a_user_row_is_listed_after_the_role_rows_and_can_be_deleted(api, db, setup):
    http = await as_admin(api)
    user_id = await staff_id(db)

    r = await http.put("/access", json=staff_row(role=None, user_id=str(user_id), allowed_tables=["mills"]))
    assert r.status_code == 200
    listed = (await http.get("/access", params={"connection_id": "plant_db"})).json()
    assert [(row["role"], row["user_email"]) for row in listed] == [("admin", None), ("staff", None), (None, STAFF)]

    deleted = await http.delete(f"/access/{r.json()['id']}")

    assert deleted.status_code == 204
    listed = (await http.get("/access", params={"connection_id": "plant_db"})).json()
    assert [row["user_id"] for row in listed] == [None, None]


async def test_putting_a_user_row_again_updates_it(api, db, setup):
    http = await as_admin(api)
    user_id = str(await staff_id(db))

    first = await http.put("/access", json=staff_row(role=None, user_id=user_id, allowed_tables=["mills"]))
    second = await http.put("/access", json=staff_row(role=None, user_id=user_id, allowed_tables=["coils"]))

    assert second.json()["id"] == first.json()["id"]
    assert second.json()["allowed_tables"] == ["coils"]


async def test_a_role_row_cant_be_deleted(api, setup):
    http = await as_admin(api)
    listed = (await http.get("/access", params={"connection_id": "plant_db"})).json()

    r = await http.delete(f"/access/{listed[0]['id']}")

    assert r.status_code == 409
    assert r.json() == ROLE_ROW_KEPT


async def test_staff_get_403_on_every_access_endpoint(api, setup):
    http = await api()
    await login(http, STAFF)
    calls = [
        ("GET", "/access?connection_id=plant_db", None),
        ("PUT", "/access", staff_row(scan_limit=1_000_000_000)),
        ("DELETE", "/access/1", None),
    ]

    for method, path, body in calls:
        r = await http.request(method, path, json=body)
        assert (method, r.status_code, r.json()) == (method, 403, {"detail": "Only admins can do this."})


async def test_a_denied_column_reaches_the_next_staff_query(api, db, setup):
    http = await as_admin(api)
    assert (await http.put("/access", json=staff_row(denied_columns=["coils.weight_t"]))).status_code == 200
    staff = await db.get(User, await staff_id(db))
    user = CurrentUser(id=staff.id, email=staff.email, name=staff.name, role="staff")
    sf = session_factory(db.bind)
    # check() rejects before it would store a result or dispatch a query, so neither is needed.
    app_state = SimpleNamespace(session_factory=sf, query_service=QueryService(sf, None, get_settings(), None))

    tctx = await build_tool_context(app_state, user, "plant_db", None)
    out = await tctx.service.check(tctx.query, "SELECT weight_t FROM coils")

    assert out.status == "rejected"
    assert "Column 'weight_t' isn't available" in out.reason

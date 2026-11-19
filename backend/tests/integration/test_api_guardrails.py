"""Settings › Guardrails: each user picks their own scan limit, up to their ceiling (Review Focus 5)."""

from types import SimpleNamespace

import pytest
from sqlalchemy import delete

from selectai.api.deps import CurrentUser, build_tool_context
from selectai.appdb.accounts import create_user
from selectai.appdb.models import ConnectionAccess, User
from selectai.appdb.session import session_factory
from selectai.config import get_settings
from selectai.connections.registry import seed_connections
from tests.fixtures.api import PASSWORD, STAFF, login

pytestmark = pytest.mark.integration

CEILING = 5_000_000  # the seeded default for every role
OUT_OF_RANGE = {"detail": "Pick a limit between 1,000 and 5,000,000."}


@pytest.fixture
async def staff(db) -> User:
    await seed_connections(db, get_settings())
    return await create_user(db, STAFF, "Staff", "staff", PASSWORD)


async def as_staff(api):
    http = await api()
    await login(http, STAFF)
    return http


def plant(body: dict) -> dict:
    return next(c for c in body["connections"] if c["connection_id"] == "plant_db")


async def set_limit(http, scan_limit):
    return await http.put("/settings/guardrails", json={"connection_id": "plant_db", "scan_limit": scan_limit})


async def test_staff_see_the_fixed_guardrails_and_their_ceiling(api, staff):
    http = await as_staff(api)

    r = await http.get("/settings/guardrails")

    assert r.status_code == 200
    settings = get_settings()
    assert r.json()["fixed"] == {
        "row_cap": settings.row_cap,
        "normal_timeout_s": settings.normal_timeout_s,
        "approved_timeout_s": settings.approved_timeout_s,
        "preview_rows": settings.preview_rows,
    }
    assert r.json()["connections"] == [
        {"connection_id": "plant_db", "name": "PLANT_DB", "ceiling": CEILING, "my_limit": None, "effective": CEILING},
        {
            "connection_id": "quality_db",
            "name": "QUALITY_DB",
            "ceiling": CEILING,
            "my_limit": None,
            "effective": CEILING,
        },
    ]


async def test_picking_a_limit_makes_it_effective(api, staff):
    http = await as_staff(api)

    r = await set_limit(http, 1_000_000)

    assert r.status_code == 200
    assert plant(r.json()) == {
        "connection_id": "plant_db",
        "name": "PLANT_DB",
        "ceiling": CEILING,
        "my_limit": 1_000_000,
        "effective": 1_000_000,
    }


@pytest.mark.parametrize("scan_limit", [6_000_000, 500], ids=["above-ceiling", "below-minimum"])
async def test_a_limit_out_of_range_gives_422(api, staff, scan_limit):
    http = await as_staff(api)

    r = await set_limit(http, scan_limit)

    assert r.status_code == 422
    assert r.json() == OUT_OF_RANGE
    assert plant((await http.get("/settings/guardrails")).json())["my_limit"] is None


async def test_clearing_the_limit_goes_back_to_the_ceiling(api, staff):
    http = await as_staff(api)
    await set_limit(http, 1_000_000)

    r = await set_limit(http, None)

    assert r.status_code == 200
    assert (plant(r.json())["my_limit"], plant(r.json())["effective"]) == (None, CEILING)


async def test_the_next_tool_context_carries_the_new_limit(api, db, staff):
    http = await as_staff(api)
    await set_limit(http, 1_000_000)
    user = CurrentUser(id=staff.id, email=staff.email, name=staff.name, role="staff")
    app_state = SimpleNamespace(session_factory=session_factory(db.bind), query_service=object())

    tctx = await build_tool_context(app_state, user, "plant_db", None)

    assert tctx.query.policy.scan_limit == 1_000_000


async def test_only_connections_the_user_can_access_are_listed_or_changed(api, db, staff):
    await db.execute(
        delete(ConnectionAccess).where(ConnectionAccess.role == "staff", ConnectionAccess.connection_id == "quality_db")
    )
    await db.commit()
    http = await as_staff(api)

    listed = await http.get("/settings/guardrails")
    r = await http.put("/settings/guardrails", json={"connection_id": "quality_db", "scan_limit": 10_000})

    assert [c["connection_id"] for c in listed.json()["connections"]] == ["plant_db"]
    assert r.status_code == 403
    assert r.json() == {"detail": "You don't have access to this database."}


async def test_settings_need_a_signed_in_user(api, staff):
    http = await api()

    assert (await http.get("/settings/guardrails")).status_code == 401
    assert (await set_limit(http, 1_000_000)).status_code == 401

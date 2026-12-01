"""Sharing a dashboard: the owner finds people by name and picks who may view it.

Nobody can be added who may not see all of its data (Review Focus 1).
"""

import uuid

import pytest
from sqlalchemy import delete, update

from selectai.appdb.accounts import create_user
from selectai.appdb.models import ConnectionAccess, Dashboard, Report, User
from tests.fixtures.api import ADMIN, OTHER, PASSWORD, STAFF, login
from tests.fixtures.dashboards import make_dashboard, make_report, restrict, share_with, user_by_email

pytestmark = pytest.mark.integration

COILS = "SELECT COUNT(*) AS coils FROM coils"
PAT = "pat@local.test"
NOT_FOUND = {"detail": "Dashboard not found."}
OWNER_ONLY = {"detail": "Only the dashboard owner can change it."}
REFUSED = {"detail": "You don't have access to the data on this dashboard."}


@pytest.fixture
async def owner(db, setup) -> User:
    return await user_by_email(db, ADMIN)


@pytest.fixture
async def staff(db, setup) -> User:
    return await user_by_email(db, STAFF)


@pytest.fixture
async def pat(db, setup) -> User:
    return await create_user(db, PAT, "Pat Lee", "staff", PASSWORD)


@pytest.fixture
async def dashboard(db, owner) -> Dashboard:
    """The admin's PLANT_DB dashboard, shared with nobody."""
    return await make_dashboard(db, owner)


@pytest.fixture
async def report(db, service, dashboard, owner) -> Report:
    return await make_report(db, service, dashboard, owner, COILS)


async def signed_in(api, email=ADMIN):
    http = await api()
    await login(http, email)
    return http


async def share(http, dashboard, *users: User):
    return await http.put(f"/dashboards/{dashboard.id}/shares", json={"user_ids": [str(u.id) for u in users]})


async def shared_with(http, dashboard) -> list[str]:
    """The emails on the share list, as the owner sees it."""
    r = await http.get(f"/dashboards/{dashboard.id}/shares")
    assert r.status_code == 200
    return [p["email"] for p in r.json()]


async def turn_off(db, user: User) -> None:
    await db.execute(update(User).where(User.id == user.id).values(is_active=False))
    await db.commit()


async def lookup(http, q: str) -> list[dict]:
    r = await http.get("/users/lookup", params={"q": q})
    assert r.status_code == 200
    return r.json()


async def test_staff_find_people_by_name_or_email(api, pat):
    http = await signed_in(api, STAFF)

    assert await lookup(http, "pa") == [{"id": str(pat.id), "name": "Pat Lee", "email": PAT}]
    assert await lookup(http, " LEE ") == await lookup(http, "pa")
    assert [p["name"] for p in await lookup(http, "@Local")] == ["Admin", "Other", "Pat Lee", "Staff"]


@pytest.mark.parametrize("q", ["", "p", " p ", "%%", "__", "nobody"])
async def test_a_short_or_unknown_search_finds_nobody(api, pat, q):
    http = await signed_in(api, STAFF)

    assert await lookup(http, q) == []


async def test_a_turned_off_account_isnt_found(api, db, pat):
    await turn_off(db, pat)
    http = await signed_in(api, STAFF)

    assert await lookup(http, "pat") == []


async def test_a_search_finds_at_most_20_people(api, db, setup):
    db.add_all(
        [User(email=f"{i}@mill.test", name=f"Worker {i:02}", role="staff", password_hash="x") for i in range(22)]
    )
    await db.commit()
    http = await signed_in(api, STAFF)

    assert [p["name"] for p in await lookup(http, "worker")] == [f"Worker {i:02}" for i in range(20)]


async def test_someone_added_can_view_it(api, dashboard, report, staff, pat):
    http = await signed_in(api)

    r = await share(http, dashboard, staff, pat)

    assert r.status_code == 200
    assert r.json() == [
        {"user_id": str(pat.id), "name": "Pat Lee", "email": PAT},
        {"user_id": str(staff.id), "name": "Staff", "email": STAFF},
    ]
    assert (await http.get(f"/dashboards/{dashboard.id}/shares")).json() == r.json()
    viewer = await signed_in(api, PAT)
    assert (await viewer.get(f"/dashboards/{dashboard.id}")).status_code == 200
    assert [d["id"] for d in (await viewer.get("/dashboards")).json()] == [str(dashboard.id)]


async def test_someone_removed_gets_404(api, dashboard, report, staff, pat):
    http = await signed_in(api)
    await share(http, dashboard, staff, pat)

    r = await share(http, dashboard, staff)

    assert [p["email"] for p in r.json()] == [STAFF]
    viewer = await signed_in(api, PAT)
    view = await viewer.get(f"/dashboards/{dashboard.id}")
    assert (view.status_code, view.json()) == (404, NOT_FOUND)
    assert (await share(http, dashboard)).json() == []


async def test_other_dashboards_keep_their_share_lists(api, db, dashboard, owner, staff, pat):
    second = await make_dashboard(db, owner)
    http = await signed_in(api)
    await share(http, second, staff)

    await share(http, dashboard, pat)

    assert await shared_with(http, second) == [STAFF]


async def test_the_owner_and_repeats_are_ignored(api, dashboard, owner, pat):
    http = await signed_in(api)

    r = await share(http, dashboard, owner, pat, pat)

    assert (r.status_code, [p["email"] for p in r.json()]) == (200, [PAT])


async def test_nobody_is_added_when_one_of_them_cant_see_a_table(api, db, dashboard, report, staff, pat):
    other = await user_by_email(db, OTHER)
    await share_with(db, dashboard, other)
    await restrict(db, "staff", ["mills"])
    http = await signed_in(api)

    r = await share(http, dashboard, other, pat)

    assert r.status_code == 422
    assert r.json() == {"detail": "Pat Lee can't see coils, so you can't share this dashboard with them."}
    assert await shared_with(http, dashboard) == [OTHER]


async def test_someone_without_the_database_cant_be_added_even_without_reports(api, db, dashboard, pat):
    """Otherwise an empty dashboard would be shared with them, and no report could go on it."""
    await db.execute(delete(ConnectionAccess).where(ConnectionAccess.role == "staff"))
    await db.commit()
    http = await signed_in(api)

    r = await share(http, dashboard, pat)

    assert r.status_code == 422
    assert r.json() == {"detail": "Pat Lee can't see PLANT_DB, so you can't share this dashboard with them."}
    assert await shared_with(http, dashboard) == []


async def test_a_turned_off_account_cant_be_added(api, db, dashboard, staff, pat):
    await turn_off(db, pat)
    http = await signed_in(api)

    r = await share(http, dashboard, staff, pat)

    assert (r.status_code, r.json()) == (422, {"detail": "Pat Lee's account is turned off."})
    assert await shared_with(http, dashboard) == []


async def test_an_unknown_user_cant_be_added(api, dashboard, staff):
    http = await signed_in(api)

    r = await http.put(f"/dashboards/{dashboard.id}/shares", json={"user_ids": [str(staff.id), str(uuid.uuid4())]})

    assert (r.status_code, r.json()) == (422, {"detail": "User not found."})
    assert await shared_with(http, dashboard) == []


async def test_a_viewer_who_loses_a_table_later_is_refused(api, db, dashboard, report, pat):
    await share(await signed_in(api), dashboard, pat)
    await restrict(db, "staff", ["mills"])
    http = await signed_in(api, PAT)
    url = f"/dashboards/{dashboard.id}"

    responses = [await http.get(url), await http.get(f"{url}/results/{report.last_result_id}")]

    assert [(r.status_code, r.json()) for r in responses] == [(403, REFUSED)] * 2


async def test_only_the_owner_sees_or_changes_the_share_list(api, db, dashboard, report, staff, pat):
    await share_with(db, dashboard, staff)
    url = f"/dashboards/{dashboard.id}/shares"

    # A viewer, someone who isn't on the list, and an admin who isn't either.
    for email, expected in [(STAFF, (403, OWNER_ONLY)), (PAT, (404, NOT_FOUND)), (OTHER, (404, NOT_FOUND))]:
        http = await signed_in(api, email)
        responses = [await http.get(url), await share(http, dashboard, pat)]
        assert [(r.status_code, r.json()) for r in responses] == [expected] * 2

    assert await shared_with(await signed_in(api), dashboard) == [STAFF]


async def test_an_owner_who_loses_a_table_cant_share_it(api, db, dashboard, report, pat):
    await restrict(db, "admin", ["mills"])
    http = await signed_in(api)

    responses = [await http.get(f"/dashboards/{dashboard.id}/shares"), await share(http, dashboard, pat)]

    assert [(r.status_code, r.json()) for r in responses] == [(403, REFUSED)] * 2


async def test_sharing_needs_a_signed_in_user(api, setup):
    http = await api()
    url = f"/dashboards/{uuid.uuid4()}/shares"

    responses = [
        await http.get("/users/lookup", params={"q": "pat"}),
        await http.get(url),
        await http.put(url, json={"user_ids": []}),
    ]

    assert [r.status_code for r in responses] == [401] * 3

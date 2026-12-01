"""Comments on a report: anyone who may view the dashboard reads and writes them, and nobody else (Review Focus 1)."""

import uuid

import pytest

from selectai.appdb.models import Dashboard, Report, User
from tests.fixtures.api import ADMIN, OTHER, STAFF, login
from tests.fixtures.dashboards import make_dashboard, make_report, restrict, share_with, user_by_email

pytestmark = pytest.mark.integration

COILS = "SELECT COUNT(*) AS coils FROM coils"
NO_REPORT = {"detail": "Report not found."}
NO_COMMENT = {"detail": "Comment not found."}
REFUSED = {"detail": "You don't have access to the data on this dashboard."}
CANT_DELETE = {"detail": "Only the author or the dashboard owner can delete this comment."}


@pytest.fixture
async def owner(db, setup) -> User:
    return await user_by_email(db, ADMIN)


@pytest.fixture
async def dashboard(db, owner) -> Dashboard:
    """The admin's dashboard, shared with the staff user and the other admin."""
    dashboard = await make_dashboard(db, owner)
    await share_with(db, dashboard, await user_by_email(db, STAFF), await user_by_email(db, OTHER))
    return dashboard


@pytest.fixture
async def report(db, service, dashboard, owner) -> Report:
    return await make_report(db, service, dashboard, owner, COILS)


async def signed_in(api, email):
    http = await api()
    await login(http, email)
    return http


async def post(http, report, body="Why the dip?") -> dict:
    r = await http.post(f"/reports/{report.id}/comments", json={"body": body})
    assert r.status_code == 201, r.text
    return r.json()


async def comments(http, report) -> list[dict]:
    r = await http.get(f"/reports/{report.id}/comments")
    assert r.status_code == 200
    return r.json()


async def test_a_viewers_comment_is_shown_to_everyone_on_the_dashboard(api, dashboard, report):
    viewer, other, owner = [await signed_in(api, email) for email in (STAFF, OTHER, ADMIN)]

    comment = await post(viewer, report, "  Why the dip?\n")

    assert comment == {
        "id": comment["id"],
        "user_name": "Staff",
        "body": "Why the dip?",
        "created_at": comment["created_at"],
        "mine": True,
        "can_delete": True,
    }
    assert await comments(viewer, report) == [comment]
    assert await comments(owner, report) == [{**comment, "mine": False}]
    assert await comments(other, report) == [{**comment, "mine": False, "can_delete": False}]
    (shown,) = (await owner.get(f"/dashboards/{dashboard.id}")).json()["reports"]
    assert shown["comment_count"] == 1


async def test_a_reports_own_comments_are_listed_oldest_first(api, db, service, dashboard, report, owner):
    second = await make_report(db, service, dashboard, owner, COILS)
    viewer, admin = await signed_in(api, STAFF), await signed_in(api, ADMIN)
    await post(viewer, report, "Why the dip?")
    await post(viewer, second, "On the other report")

    await post(admin, report, "A roll change.")
    await post(viewer, report, "Thanks.")

    assert [(c["user_name"], c["body"]) for c in await comments(viewer, report)] == [
        ("Staff", "Why the dip?"),
        ("Admin", "A roll change."),
        ("Staff", "Thanks."),
    ]


@pytest.mark.parametrize("body", ["", " \n ", "x" * 2001], ids=["empty", "blank", "too long"])
async def test_a_comment_has_1_to_2000_characters(api, report, body):
    http = await signed_in(api, STAFF)

    r = await http.post(f"/reports/{report.id}/comments", json={"body": body})

    assert r.status_code == 422
    assert await comments(http, report) == []


async def test_spaces_around_a_comment_dont_count(api, report):
    http = await signed_in(api, STAFF)

    assert (await post(http, report, " " + "x" * 2000 + " "))["body"] == "x" * 2000


@pytest.mark.parametrize("email", [STAFF, ADMIN], ids=["author", "dashboard owner"])
async def test_the_author_or_the_owner_deletes_a_comment(api, report, email):
    viewer = await signed_in(api, STAFF)
    comment, kept = await post(viewer, report), await post(viewer, report, "Still wondering.")

    r = await (await signed_in(api, email)).delete(f"/comments/{comment['id']}")

    assert r.status_code == 204
    assert await comments(viewer, report) == [kept]


async def test_another_viewer_cant_delete_it(api, report):
    """Not even an admin."""
    viewer = await signed_in(api, STAFF)
    comment = await post(viewer, report)

    r = await (await signed_in(api, OTHER)).delete(f"/comments/{comment['id']}")

    assert (r.status_code, r.json()) == (403, CANT_DELETE)
    assert await comments(viewer, report) == [comment]


async def test_someone_taken_off_the_share_list_gets_404(api, dashboard, report):
    viewer, owner = await signed_in(api, STAFF), await signed_in(api, ADMIN)
    comment = await post(viewer, report)
    await owner.put(f"/dashboards/{dashboard.id}/shares", json={"user_ids": []})
    url = f"/reports/{report.id}/comments"

    listed, posted = await viewer.get(url), await viewer.post(url, json={"body": "Hello?"})
    deleted = await viewer.delete(f"/comments/{comment['id']}")

    assert [(r.status_code, r.json()) for r in (listed, posted)] == [(404, NO_REPORT)] * 2
    assert (deleted.status_code, deleted.json()) == (404, NO_COMMENT)
    assert [c["body"] for c in await comments(owner, report)] == ["Why the dip?"]


async def test_a_missing_report_or_comment_gets_the_same_404(api, setup):
    http = await signed_in(api, STAFF)
    url = f"/reports/{uuid.uuid4()}/comments"

    listed, posted = await http.get(url), await http.post(url, json={"body": "Hello?"})
    deleted = await http.delete(f"/comments/{uuid.uuid4()}")

    assert [(r.status_code, r.json()) for r in (listed, posted)] == [(404, NO_REPORT)] * 2
    assert (deleted.status_code, deleted.json()) == (404, NO_COMMENT)


async def test_a_viewer_who_loses_a_table_loses_the_comments(api, db, report):
    """People write numbers in comments."""
    http = await signed_in(api, STAFF)
    comment = await post(http, report)
    await restrict(db, "staff", ["mills"])
    url = f"/reports/{report.id}/comments"

    responses = [
        await http.get(url),
        await http.post(url, json={"body": "Hello?"}),
        await http.delete(f"/comments/{comment['id']}"),
    ]

    assert [(r.status_code, r.json()) for r in responses] == [(403, REFUSED)] * 3


async def test_comments_need_a_signed_in_user(api, setup):
    http = await api()
    url = f"/reports/{uuid.uuid4()}/comments"

    responses = [
        await http.get(url),
        await http.post(url, json={"body": "Hello?"}),
        await http.delete(f"/comments/{uuid.uuid4()}"),
    ]

    assert [r.status_code for r in responses] == [401] * 3

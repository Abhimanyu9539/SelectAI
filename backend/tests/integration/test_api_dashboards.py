"""Dashboards: the owner makes, changes and deletes them, and the people on the share list view them.

Every view checks again that the viewer, owner included, may see every table the reports use. Reports run on the
real QueryService and PLANT_DB.
"""

import asyncio
import csv
import io
import uuid

import pytest
from sqlalchemy import delete, func, select, update

from selectai.agent.store import ConversationStore
from selectai.appdb.models import Connection, ConnectionAccess, Dashboard, Report, ReportComment, SavedQuery
from selectai.appdb.session import session_factory
from selectai.query.context import query_context_for
from tests.fixtures.answers import GOOD_ANSWER
from tests.fixtures.api import ADMIN, OTHER, STAFF, login, sql_keys_in
from tests.fixtures.dashboards import make_dashboard, make_report, restrict, share_with, user_by_email

pytestmark = pytest.mark.integration

COILS = "SELECT m.mill_code, COUNT(*) AS coils FROM coils c JOIN mills m ON m.mill_id = c.mill_id GROUP BY m.mill_code"
NOT_FOUND = {"detail": "Dashboard not found."}
REFUSED = {"detail": "You don't have access to the data on this dashboard."}
OWNER_ONLY = {"detail": "Only the dashboard owner can change it."}
EXPIRED = {"detail": "This result has expired. Ask the question again."}
CHART = {**GOOD_ANSWER["chart"], "highlight": None}


@pytest.fixture
async def owner(db, setup):
    return await user_by_email(db, ADMIN)


@pytest.fixture
async def staff(db, setup):
    return await user_by_email(db, STAFF)


@pytest.fixture
async def dashboard(db, owner) -> Dashboard:
    """The admin's PLANT_DB dashboard, shared with nobody."""
    return await make_dashboard(db, owner, folder="Mills")


@pytest.fixture
async def report(db, service, dashboard, owner) -> Report:
    """Its one report: coils per mill, with a result."""
    report = await make_report(db, service, dashboard, owner, COILS, chart=CHART)
    assert report.status == "ok"
    return report


async def signed_in(api, email=ADMIN):
    http = await api()
    await login(http, email)
    return http


async def view_and_result(http, dashboard, report) -> list[tuple[int, dict]]:
    """The status and body of the view and of the report's result."""
    url = f"/dashboards/{dashboard.id}"
    responses = [await http.get(url), await http.get(f"{url}/results/{report.last_result_id}")]
    return [(r.status_code, r.json()) for r in responses]


async def listed_ids(http) -> list[str]:
    return [d["id"] for d in (await http.get("/dashboards")).json()]


async def test_the_owner_makes_and_renames_a_dashboard(api, setup):
    http = await signed_in(api)

    created = await http.post("/dashboards", json={"name": "  Morning review ", "connection_id": "plant_db"})
    url = f"/dashboards/{created.json()['id']}"
    changed = await http.patch(url, json={"name": "Daily review", "folder": "Mills", "insights_on": False})

    assert (created.status_code, changed.status_code) == (201, 200)
    body = {
        "id": created.json()["id"],
        "name": "Morning review",
        "folder": "",
        "connection_id": "plant_db",
        "connection_name": "PLANT_DB",
        "owner_name": "Admin",
        "is_owner": True,
        "can_approve": True,
        "schedule": None,
        "next_refresh_at": None,
        "insights_on": True,
        "last_refreshed_at": None,
        "reports": [],
    }
    assert created.json() == body
    assert changed.json() == {**body, "name": "Daily review", "folder": "Mills", "insights_on": False}
    assert (await http.get(url)).json() == changed.json()
    assert (await http.get("/dashboards")).json() == [
        {
            "id": body["id"],
            "name": "Daily review",
            "folder": "Mills",
            "connection_id": "plant_db",
            "connection_name": "PLANT_DB",
            "owner_name": "Admin",
            "is_owner": True,
            "report_count": 0,
            "last_refreshed_at": None,
            "schedule": None,
        }
    ]


async def test_a_change_leaves_the_other_fields_alone(api, dashboard):
    http = await signed_in(api)
    before = (await http.get(f"/dashboards/{dashboard.id}")).json()

    r = await http.patch(f"/dashboards/{dashboard.id}", json={"name": "Daily review"})

    assert r.json() == {**before, "name": "Daily review"}


@pytest.mark.parametrize(
    "body", [{"name": " "}, {"name": "x" * 81}, {"name": None}, {"folder": "x" * 41}, {"insights_on": None}]
)
async def test_a_change_that_makes_no_sense_gives_422(api, dashboard, body):
    http = await signed_in(api)
    before = (await http.get(f"/dashboards/{dashboard.id}")).json()

    r = await http.patch(f"/dashboards/{dashboard.id}", json=body)

    assert r.status_code == 422
    assert (await http.get(f"/dashboards/{dashboard.id}")).json() == before


@pytest.mark.parametrize("body", [{"name": " "}, {"name": "x" * 81}, {"folder": "x" * 41}])
async def test_a_new_dashboard_that_makes_no_sense_gives_422(api, setup, body):
    http = await signed_in(api)

    r = await http.post("/dashboards", json={"name": "Morning review", "connection_id": "plant_db", **body})

    assert r.status_code == 422
    assert await listed_ids(http) == []


async def test_a_new_dashboard_needs_a_database_you_can_use(api, db, setup):
    http = await signed_in(api, STAFF)
    body = {"name": "Quality", "connection_id": "quality_db"}

    unknown = await http.post("/dashboards", json={**body, "connection_id": "sales_db"})
    await db.execute(update(Connection).where(Connection.id == "quality_db").values(status="disabled"))
    await db.commit()
    turned_off = await http.post("/dashboards", json=body)
    await db.execute(
        delete(ConnectionAccess).where(ConnectionAccess.role == "staff", ConnectionAccess.connection_id == "quality_db")
    )
    await db.commit()
    no_access = await http.post("/dashboards", json=body)

    assert (unknown.status_code, unknown.json()) == (404, {"detail": "That database isn't available."})
    assert (turned_off.status_code, turned_off.json()) == (409, {"detail": "This database is turned off."})
    assert (no_access.status_code, no_access.json()) == (403, {"detail": "You don't have access to this database."})
    assert await db.scalar(select(func.count()).select_from(Dashboard)) == 0


async def test_an_admin_viewer_gets_the_reports_with_their_sql(api, db, dashboard, report):
    await share_with(db, dashboard, await user_by_email(db, OTHER))
    # The report's own chart and the saved query's can differ.
    await db.execute(update(SavedQuery).values(chart_spec=None))
    db.add(ReportComment(report_id=report.id, user_id=dashboard.owner_id, body="Why the dip?"))
    await db.commit()
    http = await signed_in(api, OTHER)

    body = (await http.get(f"/dashboards/{dashboard.id}")).json()

    refreshed_at = body["last_refreshed_at"]
    assert refreshed_at is not None
    assert (body["is_owner"], body["can_approve"], body["owner_name"]) == (False, True, "Admin")
    assert body["reports"] == [
        {
            "id": str(report.id),
            "name": "Coils per mill",
            "chart_spec": CHART,
            "saved_chart_spec": None,
            "grid": {"x": 0, "y": 0, "w": 6, "h": 6},
            "refresh_mode": "with_dashboard",
            "status": "ok",
            "status_detail": None,
            "last_result_id": str(report.last_result_id),
            "last_refreshed_at": refreshed_at,
            "insight": None,
            "source_question": "How many coils per mill?",
            "comment_count": 1,
            "sql": COILS,
        }
    ]


async def test_a_staff_viewer_never_gets_sql(api, db, dashboard, report, staff):
    await share_with(db, dashboard, staff)
    http = await signed_in(api, STAFF)

    view = await http.get(f"/dashboards/{dashboard.id}")
    listed = await http.get("/dashboards")

    assert (view.status_code, listed.status_code) == (200, 200)
    assert (view.json()["can_approve"], len(view.json()["reports"])) == (False, 1)
    assert [(d["is_owner"], d["report_count"]) for d in listed.json()] == [(False, 1)]
    assert listed.json()[0]["last_refreshed_at"] == view.json()["last_refreshed_at"]
    for r in (view, listed):
        assert sql_keys_in(r.json()) == []
        assert "SELECT" not in r.text


async def test_staff_owners_never_get_sql_either(api, db, service, staff):
    mine = await make_dashboard(db, staff)
    await make_report(db, service, mine, staff, COILS)
    http = await signed_in(api, STAFF)

    responses = [
        await http.get(f"/dashboards/{mine.id}"),
        await http.patch(f"/dashboards/{mine.id}", json={"name": "Mine"}),
    ]

    for r in responses:
        assert (r.status_code, len(r.json()["reports"]), r.json()["can_approve"]) == (200, 1, True)
        assert sql_keys_in(r.json()) == []
        assert "SELECT" not in r.text


async def test_the_list_has_your_own_and_shared_dashboards_by_folder_and_name(api, db, owner, staff):
    other = await user_by_email(db, OTHER)
    await make_dashboard(db, staff, name="Zinc", folder="A")
    await make_dashboard(db, staff, name="Yield", folder="B")
    shared = await make_dashboard(db, owner, name="Coils", folder="B")
    await make_dashboard(db, owner, name="Not shared", folder="A")
    await share_with(db, shared, staff, other)
    http = await signed_in(api, STAFF)

    listed = (await http.get("/dashboards")).json()

    assert [(d["folder"], d["name"], d["is_owner"], d["owner_name"]) for d in listed] == [
        ("A", "Zinc", True, "Staff"),
        ("B", "Coils", False, "Admin"),
        ("B", "Yield", True, "Staff"),
    ]


async def test_someone_not_on_the_share_list_gets_404(api, db, dashboard, report, staff):
    # Sharing another dashboard with them doesn't open this one.
    await share_with(db, await make_dashboard(db, await user_by_email(db, OTHER)), staff)
    url = f"/dashboards/{dashboard.id}"

    for email in (STAFF, OTHER):  # an admin is no exception
        http = await signed_in(api, email)
        responses = [
            await http.get(url),
            await http.patch(url, json={"name": "Mine now"}),
            await http.delete(url),
            await http.get(f"{url}/results/{report.last_result_id}"),
            await http.get(f"/dashboards/{uuid.uuid4()}"),
        ]
        assert [(r.status_code, r.json()) for r in responses] == [(404, NOT_FOUND)] * 5
        assert str(dashboard.id) not in await listed_ids(http)


async def test_a_viewer_who_loses_a_table_loses_the_dashboard(api, db, dashboard, report, staff):
    await share_with(db, dashboard, staff)
    http = await signed_in(api, STAFF)
    assert [status for status, _ in await view_and_result(http, dashboard, report)] == [200, 200]

    await restrict(db, "staff", ["mills"])

    assert await view_and_result(http, dashboard, report) == [(403, REFUSED)] * 2
    assert await listed_ids(http) == []


async def test_an_owner_who_loses_a_table_can_only_delete_the_dashboard(api, db, dashboard, report):
    http = await signed_in(api)
    await restrict(db, "admin", ["mills"])

    refused = await view_and_result(http, dashboard, report)
    renamed = await http.patch(f"/dashboards/{dashboard.id}", json={"name": "Daily review"})
    listed = await listed_ids(http)
    deleted = await http.delete(f"/dashboards/{dashboard.id}")

    assert refused == [(403, REFUSED)] * 2
    assert (renamed.status_code, renamed.json()) == (403, REFUSED)
    assert listed == [str(dashboard.id)]
    assert deleted.status_code == 204


async def test_a_viewer_without_access_to_the_database_is_refused(api, db, dashboard, staff):
    await share_with(db, dashboard, staff)
    await db.execute(delete(ConnectionAccess).where(ConnectionAccess.role == "staff"))
    await db.commit()
    http = await signed_in(api, STAFF)

    r = await http.get(f"/dashboards/{dashboard.id}")

    assert (r.status_code, r.json()) == (403, REFUSED)
    assert await listed_ids(http) == []


async def test_the_tables_behind_the_result_on_show_count_after_the_sql_changes(api, db, dashboard, report, staff):
    await share_with(db, dashboard, staff)
    await restrict(db, "staff", ["mills"])
    # The owner edits the saved query. Until the next refresh, the report still shows the coils result.
    await db.execute(update(SavedQuery).values(sql="SELECT mill_code FROM mills"))
    await db.commit()
    http = await signed_in(api, STAFF)

    assert await view_and_result(http, dashboard, report) == [(403, REFUSED)] * 2


async def test_saved_sql_that_no_longer_passes_the_checks_refuses_the_view(api, db, dashboard, report):
    await db.execute(update(SavedQuery).values(sql="DELETE FROM mills"))
    await db.commit()
    http = await signed_in(api)

    assert await view_and_result(http, dashboard, report) == [(403, REFUSED)] * 2


async def test_a_reports_result_as_json_and_csv(api, db, dashboard, report, staff):
    await share_with(db, dashboard, staff)
    http = await signed_in(api, STAFF)
    url = f"/dashboards/{dashboard.id}/results/{report.last_result_id}"

    as_json, as_csv = await http.get(url), await http.get(url, params={"format": "csv"})

    assert (as_json.status_code, as_csv.status_code) == (200, 200)
    assert [c["name"] for c in as_json.json()["columns"]] == ["mill_code", "coils"]
    assert as_csv.headers["content-type"] == "text/csv; charset=utf-8"
    header, *rows = csv.reader(io.StringIO(as_csv.text.lstrip("\ufeff")))
    assert header == ["mill_code", "coils"]
    assert [[code, int(coils)] for code, coils in rows] == as_json.json()["rows"]
    assert sum(coils for _, coils in as_json.json()["rows"]) == 17_280  # every coil in the small build


async def test_only_the_results_on_show_can_be_read(api, db, service, dashboard, report, owner):
    cid = await ConversationStore(session_factory(db.bind)).create(owner.id, "plant_db", "Mill codes")
    ctx = await query_context_for(db, owner.id, "admin", "plant_db", conversation_id=cid)
    own = (await service.run(ctx, "SELECT mill_code FROM mills")).result.result_id
    elsewhere = await make_report(db, service, await make_dashboard(db, owner), owner, COILS)
    http = await signed_in(api)

    responses = [
        await http.get(f"/dashboards/{dashboard.id}/results/{result_id}")
        for result_id in (own, elsewhere.last_result_id, uuid.uuid4())
    ]

    assert [(r.status_code, r.json()) for r in responses] == [(404, EXPIRED)] * 3
    assert (await http.get(f"/results/{own}")).status_code == 200


async def test_a_viewer_cant_change_or_delete_it(api, db, dashboard, report, staff):
    await share_with(db, dashboard, staff)
    http = await signed_in(api, STAFF)
    url = f"/dashboards/{dashboard.id}"

    responses = [await http.patch(url, json={"name": "Mine now"}), await http.delete(url)]

    assert [(r.status_code, r.json()) for r in responses] == [(403, OWNER_ONLY)] * 2
    assert (await http.get(url)).json()["name"] == "Morning review"


async def test_delete_keeps_the_saved_queries(api, db, dashboard, report, staff):
    await share_with(db, dashboard, staff)
    http = await signed_in(api)
    url = f"/dashboards/{dashboard.id}"

    r = await http.delete(url)

    assert r.status_code == 204
    assert (await http.get(url)).status_code == 404
    assert await listed_ids(http) == []
    assert await db.scalar(select(func.count()).select_from(Report)) == 0
    assert await db.scalar(select(func.count()).select_from(SavedQuery)) == 1


async def test_dashboards_need_a_signed_in_user(api, setup):
    http = await api()
    url = f"/dashboards/{uuid.uuid4()}"

    responses = await asyncio.gather(
        http.post("/dashboards", json={"name": "x", "connection_id": "plant_db"}),
        http.get("/dashboards"),
        http.get(url),
        http.patch(url, json={"name": "x"}),
        http.delete(url),
        http.get(f"{url}/results/{uuid.uuid4()}"),
    )

    assert {r.status_code for r in responses} == {401}


@pytest.mark.parametrize(("sent", "insights_on"), [({}, True), ({"insights_on": True}, True), ({"insights_on": False}, False)])
async def test_a_new_dashboard_can_start_without_insights(api, setup, sent, insights_on):
    http = await signed_in(api)
    created = await http.post("/dashboards", json={"name": "Review", "connection_id": "plant_db", **sent})
    assert (created.status_code, created.json()["insights_on"]) == (201, insights_on)

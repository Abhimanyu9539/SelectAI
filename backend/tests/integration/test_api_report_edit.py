"""The owner edits, removes and arranges the reports on a dashboard."""

import uuid

import pytest
from sqlalchemy import func, select

from selectai.appdb.models import Dashboard, Report, ReportComment, SavedQuery
from selectai.dashboards.store import create_report
from tests.fixtures.answers import GOOD_ANSWER
from tests.fixtures.api import ADMIN, OTHER, STAFF, login, sql_keys_in
from tests.fixtures.dashboards import make_dashboard, make_report, restrict, share_with, user_by_email

pytestmark = pytest.mark.integration

COILS = "SELECT m.mill_code, COUNT(*) AS coils FROM coils c JOIN mills m ON m.mill_id = c.mill_id GROUP BY m.mill_code"
BAR = {
    **GOOD_ANSWER["chart"],
    "type": "bar",
    "title": "Coils per mill",
    "x": "mill_code",
    "y": [{"column": "coils", "label": "Coils", "style": "solid"}],
    "highlight": None,
}
NO_REPORT = {"detail": "Report not found."}
NO_DASHBOARD = {"detail": "Dashboard not found."}
OWNER_ONLY = {"detail": "Only the dashboard owner can change it."}
INCOMPLETE = {"detail": "The layout must list every report once."}
OFF_GRID = {"detail": "The layout doesn't fit the 12-column grid."}


@pytest.fixture
async def dashboard(db, setup) -> Dashboard:
    return await make_dashboard(db, await user_by_email(db, ADMIN))


@pytest.fixture
async def report(db, service, dashboard) -> Report:
    """Coils per mill, with a result: mill_code and coils."""
    return await make_report(db, service, dashboard, await user_by_email(db, ADMIN), COILS, chart=BAR)


@pytest.fixture
async def second(db, service, dashboard, report) -> Report:
    owner = await user_by_email(db, ADMIN)
    grid = {"x": 6, "y": 0, "w": 6, "h": 6}
    return await make_report(db, service, dashboard, owner, "SELECT mill_code FROM mills", grid=grid)


async def signed_in(api, email=ADMIN):
    http = await api()
    await login(http, email)
    return http


async def shown(http, dashboard) -> list[dict]:
    """The reports as the dashboard shows them."""
    return (await http.get(f"/dashboards/{dashboard.id}")).json()["reports"]


def item(report, x=0, y=0, w=6, h=6) -> dict:
    return {"report_id": str(report.id), "x": x, "y": y, "w": w, "h": h}


async def test_a_change_leaves_the_rest_of_the_report_alone(api, db, dashboard, report):
    db.add(ReportComment(report_id=report.id, user_id=dashboard.owner_id, body="Why the dip?"))
    await db.commit()
    http = await signed_in(api)
    [before] = await shown(http, dashboard)

    renamed = await http.patch(f"/reports/{report.id}", json={"name": " Coils by mill "})
    manual = await http.patch(f"/reports/{report.id}", json={"refresh_mode": "manual"})

    assert (renamed.status_code, manual.status_code) == (200, 200)
    assert renamed.json() == {**before, "name": "Coils by mill"}
    assert manual.json() == {**before, "name": "Coils by mill", "refresh_mode": "manual"}
    assert await shown(http, dashboard) == [manual.json()]


async def test_a_chart_must_fit_the_result_on_show(api, dashboard, report):
    http = await signed_in(api)
    url = f"/reports/{report.id}"
    area = {**BAR, "type": "area"}
    wrong = {**BAR, "x": "nope", "y": [{"column": "neither", "label": "?", "style": "solid"}]}

    changed = await http.patch(url, json={"chart_spec": area})
    refused = await http.patch(url, json={"chart_spec": wrong, "name": "Wrong"})
    [after_refusal] = await shown(http, dashboard)
    table_only = await http.patch(url, json={"chart_spec": None})

    assert (changed.status_code, changed.json()["chart_spec"]) == (200, area)
    assert (refused.status_code, refused.json()) == (
        422,
        {"detail": "Column 'nope' isn't in this result. Column 'neither' isn't in this result."},
    )
    assert after_refusal == changed.json()
    assert (table_only.status_code, table_only.json()["chart_spec"]) == (200, None)
    assert table_only.json()["saved_chart_spec"] == BAR  # the saved query keeps its own chart


async def test_a_report_without_a_result_takes_any_chart(api, db, dashboard):
    saved = SavedQuery(owner_id=dashboard.owner_id, connection_id="plant_db", question="Coils?", sql=COILS)
    db.add(saved)
    await db.commit()
    grid = {"x": 0, "y": 0, "w": 6, "h": 6}
    report = await create_report(db, dashboard.id, saved.id, "Coils", None, grid, "manual", status="new")
    http = await signed_in(api)

    r = await http.patch(f"/reports/{report.id}", json={"chart_spec": BAR})

    assert (r.status_code, r.json()["chart_spec"]) == (200, BAR)


@pytest.mark.parametrize(
    "body",
    [
        {"name": " "},
        {"name": "x" * 81},
        {"name": None},
        {"refresh_mode": "sometimes"},
        {"refresh_mode": None},
        {"chart_spec": {"type": "pie"}},
    ],
)
async def test_a_change_that_makes_no_sense_gives_422(api, dashboard, report, body):
    http = await signed_in(api)
    before = await shown(http, dashboard)

    r = await http.patch(f"/reports/{report.id}", json=body)

    assert r.status_code == 422
    assert await shown(http, dashboard) == before


async def test_a_new_layout(api, dashboard, report, second):
    http = await signed_in(api)
    layout = [item(second, 0, 0, 12, 4), item(report, 3, 4, 8, 7)]

    r = await http.put(f"/dashboards/{dashboard.id}/layout", json=layout)

    assert (r.status_code, r.json()) == (200, layout)
    grids = {s["id"]: s["grid"] for s in await shown(http, dashboard)}
    assert grids == {
        str(second.id): {"x": 0, "y": 0, "w": 12, "h": 4},
        str(report.id): {"x": 3, "y": 4, "w": 8, "h": 7},
    }


async def test_a_layout_lists_every_report_once_and_fits_the_grid(api, db, service, dashboard, report, second):
    owner = await user_by_email(db, ADMIN)
    elsewhere = await make_report(db, service, await make_dashboard(db, owner), owner, "SELECT mill_code FROM mills")
    http = await signed_in(api)
    before = await shown(http, dashboard)
    both = [item(report), item(second, x=6)]

    async def put(layout):
        r = await http.put(f"/dashboards/{dashboard.id}/layout", json=layout)
        return r.status_code, r.json()

    assert await put([]) == (422, INCOMPLETE)
    assert await put(both[:1]) == (422, INCOMPLETE)
    assert await put([both[0], both[0]]) == (422, INCOMPLETE)
    assert await put([*both, both[0]]) == (422, INCOMPLETE)
    assert await put([both[0], item(elsewhere, x=6)]) == (422, INCOMPLETE)
    assert await put([both[0], item(second, x=8)]) == (422, OFF_GRID)
    assert await shown(http, dashboard) == before


async def test_removing_a_report_keeps_its_saved_query(api, db, dashboard, report, second):
    http = await signed_in(api)

    r = await http.delete(f"/reports/{report.id}")
    again = await http.delete(f"/reports/{report.id}")

    assert (r.status_code, again.status_code, again.json()) == (204, 404, NO_REPORT)
    assert [s["id"] for s in await shown(http, dashboard)] == [str(second.id)]
    assert (await http.get(f"/saved-queries/{report.saved_query_id}")).status_code == 200
    assert (await http.delete(f"/saved-queries/{report.saved_query_id}")).status_code == 204


async def test_only_the_owner_edits_reports(api, db, dashboard, report):
    await share_with(db, dashboard, await user_by_email(db, STAFF))
    http = await api()

    async def try_all() -> list[tuple[int, dict]]:
        responses = [
            await http.patch(f"/reports/{report.id}", json={"name": "Mine now"}),
            await http.delete(f"/reports/{report.id}"),
            await http.put(f"/dashboards/{dashboard.id}/layout", json=[item(report, x=3)]),
        ]
        return [(r.status_code, r.json()) for r in responses]

    await login(http, STAFF)
    as_viewer = await try_all()
    await login(http, OTHER)
    as_stranger = await try_all()
    no_such_report = await http.patch(f"/reports/{uuid.uuid4()}", json={"name": "Mine now"})

    assert as_viewer == [(403, OWNER_ONLY)] * 3
    # A stranger can't tell someone else's report from one that doesn't exist.
    assert as_stranger == [(404, NO_REPORT), (404, NO_REPORT), (404, NO_DASHBOARD)]
    assert (no_such_report.status_code, no_such_report.json()) == (404, NO_REPORT)
    await db.refresh(report)
    assert (report.name, report.grid["x"]) == ("Coils per mill", 0)
    assert await db.scalar(select(func.count()).select_from(Report)) == 1


async def test_an_owner_who_lost_a_table_cant_edit_the_report(api, db, dashboard, report):
    http = await signed_in(api)
    await restrict(db, "admin", ["mills"])

    r = await http.patch(f"/reports/{report.id}", json={"name": "Coils"})

    assert (r.status_code, r.json()) == (403, {"detail": "You don't have access to the data on this dashboard."})


async def test_staff_never_get_the_sql_of_a_report_they_edit(api, db, service, setup):
    staff = await user_by_email(db, STAFF)
    mine = await make_report(db, service, await make_dashboard(db, staff), staff, COILS)
    http = await signed_in(api, STAFF)

    r = await http.patch(f"/reports/{mine.id}", json={"name": "Coils"})

    assert (r.status_code, r.json()["name"]) == (200, "Coils")
    assert sql_keys_in(r.json()) == []
    assert "SELECT" not in r.text


async def test_editing_needs_a_signed_in_user(api, setup):
    http = await api()
    id = uuid.uuid4()

    responses = [
        await http.patch(f"/reports/{id}", json={"name": "x"}),
        await http.delete(f"/reports/{id}"),
        await http.put(f"/dashboards/{id}/layout", json=[]),
    ]

    assert [r.status_code for r in responses] == [401] * 3

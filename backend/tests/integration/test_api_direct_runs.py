"""Direct runs: rerun a saved query, give the go-ahead for a large one, and poll it.

They run on the real QueryService and PLANT_DB, with approved queries on InlineDispatcher.
"""

import asyncio
import uuid

import pytest
from sqlalchemy import delete, select, update

from selectai.appdb.models import Connection, ConnectionAccess, QueryRun, SavedQuery, User
from selectai.appdb.saved_queries import create_saved_query
from selectai.connections.registry import set_scan_limit
from selectai.query.dispatch import InlineDispatcher
from tests.fixtures.api import ADMIN, OTHER, STAFF, login, poll_run, sql_keys_in

pytestmark = pytest.mark.integration

MILLS = "SELECT mill_code FROM mills ORDER BY mill_code"
COUNT_EVENTS = "SELECT COUNT(*) AS events FROM coil_events"  # 138,240 rows scanned
NOT_FOUND = {"detail": "Saved query not found."}
NO_RUN = {"detail": "Query run not found."}


async def saved(db, sql, email=STAFF) -> str:
    """The path of a query this user saved."""
    owner_id = await db.scalar(select(User.id).where(User.email == email))
    return f"/saved-queries/{(await create_saved_query(db, owner_id, 'plant_db', 'A question', sql, None)).id}"


async def signed_in(api, email=STAFF):
    http = await api()
    await login(http, email)
    return http


async def restrict_staff(db, tables) -> None:
    await db.execute(update(ConnectionAccess).where(ConnectionAccess.role == "staff").values(allowed_tables=tables))
    await db.commit()


async def test_running_a_saved_query_gives_a_result(api, db, setup):
    url = await saved(db, MILLS)
    http = await signed_in(api)

    r = await http.post(f"{url}/run")

    assert r.status_code == 200
    view = r.json()
    assert view == {
        "status": "ok",
        "reason": None,
        "result_id": view["result_id"],
        "rows_returned": 4,
        "truncated": False,
        "duration_s": view["duration_s"],
        "approval": None,
    }
    assert "SELECT" not in r.text and sql_keys_in(view) == []
    result = (await http.get(f"/results/{view['result_id']}")).json()
    assert [c["name"] for c in result["columns"]] == ["mill_code"]
    assert len(result["rows"]) == 4
    run = await db.scalar(select(QueryRun))
    assert (str(run.saved_query_id), run.conversation_id) == (url.rsplit("/")[-1], None)


async def test_a_large_query_runs_only_after_the_go_ahead(api, db, setup):
    await set_scan_limit(db, "staff", "plant_db", 100_000)
    url = await saved(db, COUNT_EVENTS)
    http = await signed_in(api)

    asked = await http.post(f"{url}/run")
    approved = await http.post(f"{url}/approve")
    done = await poll_run(http, approved.json()["run_id"])

    assert asked.status_code == 200
    view = asked.json()
    assert (view["status"], view["reason"], view["result_id"]) == ("needs_approval", None, None)
    approval = view["approval"]
    assert approval["tables"] == ["coil_events"]
    assert approval["rows_scanned_estimate"] > approval["scan_limit"] == 100_000
    assert approval["estimated_time"] == "under a second"
    assert approved.status_code == 202
    assert (done["status"], done["rows_returned"], done["reason"]) == ("ok", 1, None)
    assert (await http.get(f"/results/{done['result_id']}")).json()["rows"] == [[138_240]]
    run = await db.get(QueryRun, uuid.UUID(approved.json()["run_id"]))
    assert run.approval_id is not None
    assert str(run.saved_query_id) == url.rsplit("/")[-1]
    for body in (view, approved.json(), done):
        assert sql_keys_in(body) == [] and "SELECT" not in str(body)


async def test_a_large_query_asks_again_on_the_next_run(api, db, setup):
    """An approved run can take minutes, so it never runs inside the request, also when it was approved before."""
    url = await saved(db, COUNT_EVENTS)
    http = await signed_in(api)
    first = await poll_run(http, (await http.post(f"{url}/approve")).json()["run_id"])

    again = (await http.post(f"{url}/run")).json()
    approved_again = await poll_run(http, (await http.post(f"{url}/approve")).json()["run_id"])

    assert (first["status"], approved_again["status"]) == ("ok", "ok")
    assert (again["status"], again["result_id"]) == ("needs_approval", None)
    assert again["approval"]["tables"] == ["coil_events"]


async def test_a_run_is_running_until_it_ends_and_only_its_owner_sees_it(api, db, setup, monkeypatch):
    release = asyncio.Event()
    run_approved = InlineDispatcher.run_approved

    async def wait_first(*args):
        await release.wait()
        return await run_approved(*args)

    monkeypatch.setattr(InlineDispatcher, "run_approved", wait_first)
    url = await saved(db, COUNT_EVENTS)
    http = await signed_in(api)

    run_id = (await http.post(f"{url}/approve")).json()["run_id"]
    at_once = await http.get(f"/query-runs/{run_id}")
    async with asyncio.timeout(5):
        while await db.scalar(select(QueryRun.status)) != "queued":
            await asyncio.sleep(0.05)
    queued = await http.get(f"/query-runs/{run_id}")
    await login(http, OTHER)
    others_running = await http.get(f"/query-runs/{run_id}")
    release.set()
    await login(http, STAFF)
    done = await poll_run(http, run_id)
    await login(http, OTHER)
    others_done = await http.get(f"/query-runs/{run_id}")

    assert at_once.json()["status"] == queued.json()["status"] == "running"
    assert done["status"] == "ok"
    for r in (others_running, others_done, await http.get(f"/query-runs/{uuid.uuid4()}")):
        assert (r.status_code, r.json()) == (404, NO_RUN)


async def test_a_run_uses_the_owners_access_as_it_is_now(api, db, setup):
    url = await saved(db, "SELECT coil_number FROM coils WHERE coil_id = 1")
    http = await signed_in(api)
    assert (await http.post(f"{url}/run")).json()["status"] == "ok"

    await restrict_staff(db, ["mills"])
    run = (await http.post(f"{url}/run")).json()
    approve = await http.post(f"{url}/approve")

    assert (run["status"], run["result_id"]) == ("rejected", None)
    assert run["reason"].startswith("Table 'coils' isn't available")
    assert (approve.status_code, approve.json()) == (422, {"detail": run["reason"]})


async def test_saved_sql_is_checked_again_when_it_runs(api, db, setup):
    url = await saved(db, MILLS)
    count = await saved(db, "SELECT COUNT(*) AS n FROM mills")
    await db.execute(update(SavedQuery).where(SavedQuery.sql == MILLS).values(sql="DELETE FROM mills"))
    await db.commit()
    http = await signed_in(api)

    run = await http.post(f"{url}/run")
    approve = await http.post(f"{url}/approve")

    assert run.json()["status"] == "rejected"
    assert approve.status_code == 422
    left = (await http.post(f"{count}/run")).json()
    assert (await http.get(f"/results/{left['result_id']}")).json()["rows"] == [[4]]


async def test_only_the_owner_can_run_or_approve(api, db, setup):
    url = await saved(db, MILLS)
    http = await signed_in(api, ADMIN)

    responses = [await http.post(f"{url}/run"), await http.post(f"{url}/approve")]

    assert [(r.status_code, r.json()) for r in responses] == [(404, NOT_FOUND)] * 2
    assert await db.scalar(select(QueryRun.id)) is None


async def test_no_run_without_access_or_on_a_database_that_is_off(api, db, setup):
    url = await saved(db, MILLS)
    http = await signed_in(api)

    await db.execute(update(Connection).values(status="disabled"))
    await db.commit()
    off = [await http.post(f"{url}/run"), await http.post(f"{url}/approve")]
    await db.execute(delete(ConnectionAccess).where(ConnectionAccess.role == "staff"))
    await db.commit()
    no_access = [await http.post(f"{url}/run"), await http.post(f"{url}/approve")]

    assert [(r.status_code, r.json()) for r in off] == [(409, {"detail": "This database is turned off."})] * 2
    refused = {"detail": "You don't have access to this database."}
    assert [(r.status_code, r.json()) for r in no_access] == [(403, refused)] * 2
    assert await db.scalar(select(QueryRun.id)) is None


async def test_a_query_that_fails_says_why(api, db, setup):
    http = await signed_in(api)

    r = await http.post(f"{await saved(db, 'SELECT 1 / (mill_id - mill_id) AS x FROM mills')}/run")

    assert r.status_code == 200
    assert (r.json()["status"], r.json()["reason"]) == ("error", "division by zero")


async def test_runs_need_a_signed_in_user(api, setup):
    http = await api()
    id = uuid.uuid4()

    responses = [
        await http.post(f"/saved-queries/{id}/run"),
        await http.post(f"/saved-queries/{id}/approve"),
        await http.get(f"/query-runs/{id}"),
    ]

    assert [r.status_code for r in responses] == [401, 401, 401]

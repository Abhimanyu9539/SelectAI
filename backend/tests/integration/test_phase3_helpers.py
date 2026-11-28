"""What the phase 3 tasks share: the report behind a run, a user's query context, and the answer behind a saved query."""

import uuid

import pytest
from sqlalchemy import select

from selectai.appdb.models import Dashboard, QueryRun, Report, SavedQuery
from selectai.connections.registry import NoAccess, UnknownConnection
from selectai.query.context import query_context_for
from tests.fixtures.agent import QUESTION
from tests.fixtures.api import ADMIN, STAFF, wait_for
from tests.integration.test_api_saved_queries import TURN, answered, save
from tests.integration.test_policy_phase2 import remove_staff_row, restrict_staff, user_id

pytestmark = pytest.mark.integration

MILLS = "SELECT mill_code FROM mills"


async def add_report(db, owner_id: uuid.UUID) -> Report:
    dashboard = Dashboard(owner_id=owner_id, connection_id="plant_db", name="Morning review")
    saved = SavedQuery(owner_id=owner_id, connection_id="plant_db", question="Mill codes", sql=MILLS)
    db.add_all([dashboard, saved])
    await db.flush()
    report = Report(
        dashboard_id=dashboard.id, saved_query_id=saved.id, name="Mill codes", grid={"x": 0, "y": 0, "w": 6, "h": 6}
    )
    db.add(report)
    await db.commit()
    return report


async def test_run_and_check_store_the_report_they_are_for(db, setup, service):
    owner_id = await user_id(db, ADMIN)
    report = await add_report(db, owner_id)
    ctx = await query_context_for(
        db, owner_id, "admin", "plant_db", saved_query_id=report.saved_query_id, report_id=report.id
    )

    ran = await service.run(ctx, MILLS)
    checked = await service.check(ctx, MILLS)

    assert (ran.status, checked.status) == ("ok", "ok")
    for run_id in (ran.run_id, checked.run_id):
        run = await db.get(QueryRun, run_id)
        assert (run.report_id, run.saved_query_id) == (report.id, report.saved_query_id)
        assert (run.user_id, run.conversation_id) == (owner_id, None)


async def test_a_context_needs_access_to_a_known_database(db, setup):
    staff_id = await user_id(db, STAFF)
    await remove_staff_row(db, "plant_db")

    with pytest.raises(NoAccess):
        await query_context_for(db, staff_id, "staff", "plant_db")
    with pytest.raises(UnknownConnection) as unknown:
        await query_context_for(db, staff_id, "staff", "sales_db")
    assert not isinstance(unknown.value, NoAccess)


async def test_a_context_has_only_the_tables_the_user_may_see_now(db, setup):
    staff_id = await user_id(db, STAFF)
    before = await query_context_for(db, staff_id, "staff", "plant_db")

    await restrict_staff(db, "plant_db", ["mills"])
    after = await query_context_for(db, staff_id, "staff", "plant_db")

    assert "coils" in [t.name for t in before.catalog.tables]
    assert [t.name for t in after.catalog.tables] == ["mills"]
    assert after.policy.allowed_tables == frozenset({"mills"})


async def test_a_saved_answer_keeps_where_it_came_from(api, db, setup):
    http, cid = await answered(api, script=[*TURN, *TURN])
    await http.post(f"/conversations/{cid}/messages", json={"question": QUESTION})
    await wait_for(http, cid, "answered", "failed")

    await save(http, cid, turn=1)

    source = (await db.execute(select(SavedQuery.source_conversation_id, SavedQuery.source_turn))).one()
    assert source == (uuid.UUID(cid), 1)

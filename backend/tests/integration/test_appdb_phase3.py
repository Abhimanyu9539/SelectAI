import uuid

import pytest
from alembic import command
from sqlalchemy import create_engine, delete, func, inspect, select, text
from sqlalchemy.exc import IntegrityError

from selectai.appdb.models import (
    Conversation,
    Dashboard,
    DashboardShare,
    QueryRun,
    Report,
    ReportComment,
    SavedQuery,
)
from tests.integration.test_appdb_phase2 import add_user_and_connection, alembic_config, migrate_fresh

pytestmark = pytest.mark.integration

NEW_TABLES = {"dashboards", "dashboard_shares", "reports", "report_comments"}


async def add_report(db, **report_fields) -> Report:
    """A user's dashboard with one report on it, made from a saved query."""
    user, connection = await add_user_and_connection(db)
    dashboard = Dashboard(owner_id=user.id, connection_id=connection.id, name="Morning review")
    saved = SavedQuery(
        owner_id=user.id, connection_id=connection.id, question="Mill codes", sql="SELECT mill_code FROM mills"
    )
    db.add_all([dashboard, saved])
    await db.flush()
    report = Report(
        dashboard_id=dashboard.id,
        saved_query_id=saved.id,
        name="Mill codes",
        grid={"x": 0, "y": 0, "w": 6, "h": 6},
        **report_fields,
    )
    db.add(report)
    await db.flush()
    return report


async def owner_of(db, report: Report) -> uuid.UUID:
    return await db.scalar(select(Dashboard.owner_id).where(Dashboard.id == report.dashboard_id))


async def test_new_tables_exist(db):
    conn = await db.connection()
    names = await conn.run_sync(lambda sync_conn: inspect(sync_conn).get_table_names())
    assert NEW_TABLES <= set(names)


async def test_defaults_of_a_new_dashboard_and_report(db):
    report = await add_report(db)
    dashboard = await db.get(Dashboard, report.dashboard_id)
    await db.refresh(dashboard)
    await db.refresh(report)

    assert (dashboard.folder, dashboard.schedule, dashboard.insights_on) == ("", None, True)
    assert (report.refresh_mode, report.status) == ("with_dashboard", "new")


async def test_a_dashboard_is_shared_once_with_each_person(db):
    report = await add_report(db)
    user_id = await owner_of(db, report)
    # Core inserts: the session would refuse the second row before Postgres saw it.
    share = DashboardShare.__table__.insert().values(dashboard_id=report.dashboard_id, user_id=user_id)
    await db.execute(share)
    with pytest.raises(IntegrityError, match="dashboard_shares_pkey"):
        await db.execute(share)


@pytest.mark.parametrize(
    "field, value, constraint",
    [
        ("refresh_mode", "sometimes", "ck_reports_refresh_mode"),
        ("status", "bogus", "ck_reports_status"),
    ],
)
async def test_unknown_refresh_mode_or_status_is_refused(db, field, value, constraint):
    with pytest.raises(IntegrityError, match=constraint):
        await add_report(db, **{field: value})


async def test_a_saved_query_in_a_report_cannot_be_deleted(db):
    report = await add_report(db)
    with pytest.raises(IntegrityError, match="reports_saved_query_id_fkey"):
        await db.execute(delete(SavedQuery).where(SavedQuery.id == report.saved_query_id))


async def test_deleting_a_dashboard_deletes_its_reports_and_comments(db):
    report = await add_report(db)
    db.add(ReportComment(report_id=report.id, user_id=await owner_of(db, report), body="Why the dip?"))
    await db.flush()

    await db.execute(delete(Dashboard).where(Dashboard.id == report.dashboard_id))

    assert await db.scalar(select(func.count()).select_from(Report)) == 0
    assert await db.scalar(select(func.count()).select_from(ReportComment)) == 0


async def test_a_run_stays_in_the_audit_log_when_its_report_is_deleted(db):
    report = await add_report(db)
    run = QueryRun(
        user_id=await owner_of(db, report),
        connection_id="plant_db",
        sql="SELECT mill_code FROM mills",
        sql_hash="x",
        status="ok",
        report_id=report.id,
    )
    db.add(run)
    await db.flush()

    await db.execute(delete(Report).where(Report.id == report.id))

    await db.refresh(run)
    assert run.report_id is None


async def test_a_saved_query_outlives_the_conversation_it_came_from(db):
    # The nightly purge deletes old conversations.
    user, connection = await add_user_and_connection(db)
    conversation = Conversation(user_id=user.id, connection_id=connection.id, status="answered", turn=1)
    db.add(conversation)
    await db.flush()
    saved = SavedQuery(
        owner_id=user.id,
        connection_id=connection.id,
        question="Mill codes",
        sql="SELECT mill_code FROM mills",
        source_conversation_id=conversation.id,
        source_turn=1,
    )
    db.add(saved)
    await db.flush()

    await db.execute(delete(Conversation).where(Conversation.id == conversation.id))

    await db.refresh(saved)
    assert saved.source_conversation_id is None


def test_upgrade_from_0002_keeps_data(app_db):
    migrate_fresh(app_db, "0002")
    engine = create_engine(app_db)
    try:
        with engine.begin() as conn:
            user_id = conn.execute(
                text(
                    "INSERT INTO users (email, name, password_hash, role) "
                    "VALUES ('staff@local.test', 'Staff', 'x', 'staff') RETURNING id"
                )
            ).scalar_one()
            conn.execute(
                text(
                    "INSERT INTO connections (id, name, engine, dialect, encrypted_url) "
                    "VALUES ('plant_db', 'PLANT_DB', 'postgresql', 'postgres', 'x')"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO saved_queries (owner_id, connection_id, question, sql) "
                    "VALUES (:owner_id, 'plant_db', 'Mill codes', 'SELECT mill_code FROM mills')"
                ),
                {"owner_id": user_id},
            )

        command.upgrade(alembic_config(app_db), "head")

        with engine.connect() as conn:
            saved = conn.execute(
                text("SELECT question, sql, source_conversation_id, source_turn FROM saved_queries")
            ).all()
            assert saved == [("Mill codes", "SELECT mill_code FROM mills", None, None)]
    finally:
        engine.dispose()
        # Leave the database as the app_db fixture made it.
        migrate_fresh(app_db, "head")

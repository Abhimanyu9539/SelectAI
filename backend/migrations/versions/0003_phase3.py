"""Phase 3 tables and columns. Written by hand; keep in step with selectai/appdb/models.py.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-24
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def uuid_pk() -> sa.Column:
    return sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()"))


def timestamp(name: str) -> sa.Column:
    """created_at or updated_at: set to now() on insert."""
    return sa.Column(name, sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.func.now())


def upgrade() -> None:
    op.create_table(
        "dashboards",
        uuid_pk(),
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("connection_id", sa.Text(), sa.ForeignKey("connections.id"), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("folder", sa.Text(), nullable=False, server_default=""),
        sa.Column("schedule", sa.Text(), nullable=True),
        sa.Column("insights_on", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("next_refresh_at", sa.TIMESTAMP(timezone=True), nullable=True),
        timestamp("updated_at"),
        timestamp("created_at"),
    )
    op.create_table(
        "dashboard_shares",
        sa.Column("dashboard_id", sa.Uuid(), sa.ForeignKey("dashboards.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        timestamp("created_at"),
    )
    op.create_table(
        "reports",
        uuid_pk(),
        sa.Column("dashboard_id", sa.Uuid(), sa.ForeignKey("dashboards.id", ondelete="CASCADE"), nullable=False),
        # A saved query can't be deleted while a report uses it.
        sa.Column("saved_query_id", sa.Uuid(), sa.ForeignKey("saved_queries.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("chart_spec", JSONB(), nullable=True),
        sa.Column("grid", JSONB(), nullable=False),  # {"x", "y", "w", "h"}
        sa.Column("refresh_mode", sa.Text(), nullable=False, server_default="with_dashboard"),
        sa.Column("status", sa.Text(), nullable=False, server_default="new"),
        sa.Column("status_detail", JSONB(), nullable=True),
        sa.Column("last_run_id", sa.Uuid(), nullable=True),  # no foreign key: the purge keeps this run
        sa.Column("last_result_id", sa.Uuid(), nullable=True),
        sa.Column("last_refreshed_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("refresh_started_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("insight", sa.Text(), nullable=True),
        timestamp("created_at"),
        sa.CheckConstraint("refresh_mode IN ('with_dashboard', 'manual')", name="ck_reports_refresh_mode"),
        sa.CheckConstraint(
            "status IN ('new', 'refreshing', 'ok', 'needs_approval', 'failed')", name="ck_reports_status"
        ),
    )
    op.create_table(
        "report_comments",
        uuid_pk(),
        sa.Column("report_id", sa.Uuid(), sa.ForeignKey("reports.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        timestamp("created_at"),
    )

    op.add_column(
        "query_runs",
        sa.Column("report_id", sa.Uuid(), sa.ForeignKey("reports.id", ondelete="SET NULL"), nullable=True),
    )
    op.add_column(
        "saved_queries",
        sa.Column(
            "source_conversation_id",
            sa.Uuid(),
            sa.ForeignKey("conversations.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column("saved_queries", sa.Column("source_turn", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("saved_queries", "source_turn")
    op.drop_column("saved_queries", "source_conversation_id")
    op.drop_column("query_runs", "report_id")
    for table in ["report_comments", "reports", "dashboard_shares", "dashboards"]:
        op.drop_table(table)

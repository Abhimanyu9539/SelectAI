"""Phase 2 tables and columns. Written by hand; keep in step with selectai/appdb/models.py.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-22
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def uuid_pk() -> sa.Column:
    return sa.Column(
        "id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")
    )


def created_at() -> sa.Column:
    return sa.Column(
        "created_at",
        sa.TIMESTAMP(timezone=True),
        nullable=False,
        server_default=sa.func.now(),
    )


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")
        ),
    )

    op.add_column("conversations", sa.Column("share_token", sa.Text(), nullable=True))
    # add_column ignores unique=True, so the constraint gets the name Postgres gives a unique column.
    op.create_unique_constraint(
        "conversations_share_token_key", "conversations", ["share_token"]
    )
    op.add_column(
        "conversations",
        sa.Column("overrides", JSONB(), nullable=False, server_default="{}"),
    )

    # An access row is either for a role or for one user.
    op.add_column(
        "connection_access",
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=True,
        ),
    )
    op.alter_column("connection_access", "role", nullable=True)
    op.create_check_constraint(
        "ck_connection_access_role_or_user",
        "connection_access",
        "(role IS NULL) <> (user_id IS NULL)",
    )
    op.create_index(
        "ix_connection_access_user_id_connection_id",
        "connection_access",
        ["user_id", "connection_id"],
        unique=True,
        postgresql_where=sa.text("user_id IS NOT NULL"),
    )

    op.create_table(
        "user_scan_limits",
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "connection_id",
            sa.Text(),
            sa.ForeignKey("connections.id"),
            primary_key=True,
        ),
        sa.Column("scan_limit", sa.BigInteger(), nullable=False),
        created_at(),
    )
    op.create_table(
        "saved_queries",
        uuid_pk(),
        sa.Column(
            "owner_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "connection_id", sa.Text(), sa.ForeignKey("connections.id"), nullable=False
        ),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("sql", sa.Text(), nullable=False),
        sa.Column("chart_spec", JSONB(), nullable=True),
        sa.Column(
            "updated_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        created_at(),
    )
    op.create_table(
        "feedback",
        uuid_pk(),
        sa.Column(
            "conversation_id",
            sa.Uuid(),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("turn", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("rating", sa.Text(), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False, server_default="open"),
        sa.Column("resolved_by", sa.Uuid(), nullable=True),
        sa.Column("resolution", sa.Text(), nullable=True),
        created_at(),
        sa.CheckConstraint("rating IN ('up', 'down')", name="ck_feedback_rating"),
        sa.CheckConstraint("status IN ('open', 'resolved')", name="ck_feedback_status"),
        sa.UniqueConstraint("conversation_id", "turn", "user_id"),
    )
    op.create_table(
        "verified_examples",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "connection_id", sa.Text(), sa.ForeignKey("connections.id"), nullable=False
        ),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("sql", sa.Text(), nullable=False),
        sa.Column("tables", ARRAY(sa.Text()), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("approved_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        created_at(),
        sa.CheckConstraint(
            "source IN ('feedback', 'saved_query', 'manual')",
            name="ck_verified_examples_source",
        ),
    )

    op.add_column(
        "query_runs",
        sa.Column("tables", ARRAY(sa.Text()), nullable=False, server_default="{}"),
    )
    op.add_column(
        "query_runs",
        sa.Column(
            "saved_query_id",
            sa.Uuid(),
            sa.ForeignKey("saved_queries.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("query_runs", "saved_query_id")
    op.drop_column("query_runs", "tables")
    for table in ["verified_examples", "feedback", "saved_queries", "user_scan_limits"]:
        op.drop_table(table)
    # Dropping user_id also drops its check, index and foreign key. Per-user rows can't survive phase 1.
    op.drop_column("connection_access", "user_id")
    op.execute("DELETE FROM connection_access WHERE role IS NULL")
    op.alter_column("connection_access", "role", nullable=False)
    op.drop_column("conversations", "overrides")
    op.drop_column("conversations", "share_token")
    op.drop_column("users", "is_active")

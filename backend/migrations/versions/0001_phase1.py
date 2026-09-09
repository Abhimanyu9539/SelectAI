"""Phase 1 tables. Written by hand; keep in step with selectai/appdb/models.py.

Revision ID: 0001
Revises:
Create Date: 2026-12-14
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def uuid_pk() -> sa.Column:
    return sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()"))


def created_at() -> sa.Column:
    return sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.func.now())


def upgrade() -> None:
    op.create_table(
        "users",
        uuid_pk(),
        sa.Column("email", sa.Text(), nullable=False, unique=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        created_at(),
        sa.CheckConstraint("role IN ('admin', 'staff')", name="ck_users_role"),
    )
    op.create_table(
        "connections",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("engine", sa.Text(), nullable=False),
        sa.Column("dialect", sa.Text(), nullable=False),
        sa.Column("encrypted_url", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False, server_default="ok"),
        sa.Column("rows_per_second", sa.Float(), nullable=True),
        created_at(),
        sa.CheckConstraint("engine IN ('postgresql')", name="ck_connections_engine"),
        sa.CheckConstraint("dialect IN ('postgres')", name="ck_connections_dialect"),
    )
    op.create_table(
        "connection_access",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("connection_id", sa.Text(), sa.ForeignKey("connections.id"), nullable=False),
        sa.Column("allowed_tables", ARRAY(sa.Text()), nullable=True),  # NULL means all tables
        sa.Column("denied_columns", ARRAY(sa.Text()), nullable=False, server_default="{}"),
        sa.Column("scan_limit", sa.BigInteger(), nullable=False),
        created_at(),
        sa.UniqueConstraint("role", "connection_id"),
    )
    op.create_table(
        "schema_tables",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("connection_id", sa.Text(), sa.ForeignKey("connections.id"), nullable=False),
        sa.Column("schema_name", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("row_count_estimate", sa.BigInteger(), nullable=False),
        sa.Column("synced_at", sa.TIMESTAMP(timezone=True), nullable=False),
        created_at(),
        sa.UniqueConstraint("connection_id", "name"),
    )
    op.create_table(
        "schema_columns",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("table_id", sa.Integer(), sa.ForeignKey("schema_tables.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("data_type", sa.Text(), nullable=False),
        sa.Column("is_primary_key", sa.Boolean(), nullable=False),
        sa.Column("references", sa.Text(), nullable=True),  # "table.column"
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        created_at(),
    )
    op.create_table(
        "glossary_terms",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("connection_id", sa.Text(), sa.ForeignKey("connections.id"), nullable=False),
        sa.Column("term", sa.Text(), nullable=False),
        sa.Column("meaning_label", sa.Text(), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False),
        sa.Column("tables", ARRAY(sa.Text()), nullable=False),
        sa.Column("columns", ARRAY(sa.Text()), nullable=False),
        sa.Column("sql_snippet", sa.Text(), nullable=True),
        created_at(),
    )
    op.create_table(
        "conversations",
        uuid_pk(),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("connection_id", sa.Text(), sa.ForeignKey("connections.id"), nullable=False),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("turn", sa.Integer(), nullable=False),
        sa.Column("pending", JSONB(), nullable=True),
        sa.Column("answer", JSONB(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("search_doc", sa.Text(), nullable=False, server_default=""),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.func.now()),
        created_at(),
        sa.CheckConstraint(
            "status IN ('running', 'awaiting_clarification', 'awaiting_approval', 'answered', 'failed')",
            name="ck_conversations_status",
        ),
    )
    op.create_index("ix_conversations_user_id_updated_at", "conversations", ["user_id", sa.text("updated_at DESC")])
    op.create_index(
        "ix_conversations_search_doc",
        "conversations",
        [sa.text("to_tsvector('english', search_doc)")],
        postgresql_using="gin",
    )
    op.create_table(
        "messages",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "conversation_id", sa.Uuid(), sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("content", JSONB(), nullable=False),
        created_at(),
        sa.UniqueConstraint("conversation_id", "position"),
    )
    op.create_table(
        "agent_steps",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "conversation_id", sa.Uuid(), sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("turn", sa.Integer(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.Text(), nullable=False),
        sa.Column("payload", JSONB(), nullable=False),
        created_at(),
        sa.UniqueConstraint("conversation_id", "seq"),
    )
    op.create_table(
        "query_runs",
        uuid_pk(),
        sa.Column(
            "conversation_id", sa.Uuid(), sa.ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True
        ),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("connection_id", sa.Text(), nullable=False),
        sa.Column("sql", sa.Text(), nullable=False),
        sa.Column("final_sql", sa.Text(), nullable=True),
        sa.Column("sql_hash", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("rows_scanned_estimate", sa.BigInteger(), nullable=True),
        sa.Column("rows_returned", sa.Integer(), nullable=True),
        sa.Column("truncated", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("duration_s", sa.Float(), nullable=True),
        sa.Column("result_id", sa.Uuid(), nullable=True, unique=True),
        sa.Column("result_columns", JSONB(), nullable=True),
        sa.Column("result_rows", JSONB(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("approval_id", sa.Uuid(), nullable=True),
        created_at(),
        sa.CheckConstraint(
            "status IN ('ok', 'rejected', 'needs_approval', 'queued', 'timeout', 'error')",
            name="ck_query_runs_status",
        ),
    )
    op.create_table(
        "approvals",
        uuid_pk(),
        sa.Column("sql_hash", sa.Text(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("connection_id", sa.Text(), nullable=False),
        sa.Column("approved_by", sa.Uuid(), nullable=False),
        created_at(),
    )
    op.create_index("ix_approvals_sql_hash", "approvals", ["sql_hash"])


def downgrade() -> None:
    for table in [
        "approvals", "query_runs", "agent_steps", "messages", "conversations", "glossary_terms",
        "schema_columns", "schema_tables", "connection_access", "connections", "users",
    ]:
        op.drop_table(table)

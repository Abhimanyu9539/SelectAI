"""The app tables: 11 from phase 1 (migrations/versions/0001_phase1.py), 4 from phase 2 (0002_phase2.py)
and 4 from phase 3 (0003_phase3.py). Phases 2 and 3 also add columns to earlier tables. Keep the models and
migrations in step."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TIMESTAMP
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

UUID_DEFAULT = text("gen_random_uuid()")


class Base(DeclarativeBase):
    type_annotation_map = {
        str: Text,
        datetime: TIMESTAMP(timezone=True),
        list[str]: ARRAY(Text),
    }

    # Every table has created_at.
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('admin', 'staff')", name="ck_users_role"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=UUID_DEFAULT)
    email: Mapped[str] = mapped_column(unique=True)
    name: Mapped[str]
    password_hash: Mapped[str]
    role: Mapped[str]
    is_active: Mapped[bool] = mapped_column(server_default=text("true"))


class Connection(Base):
    __tablename__ = "connections"
    __table_args__ = (
        CheckConstraint("engine IN ('postgresql')", name="ck_connections_engine"),
        CheckConstraint("dialect IN ('postgres')", name="ck_connections_dialect"),
    )

    id: Mapped[str] = mapped_column(primary_key=True)  # plant_db, quality_db
    name: Mapped[str]
    engine: Mapped[str]
    dialect: Mapped[str]
    encrypted_url: Mapped[str]
    status: Mapped[str] = mapped_column(server_default="ok")
    rows_per_second: Mapped[float | None]


class ConnectionAccess(Base):
    """One row for a role, or for one user, on a connection."""

    __tablename__ = "connection_access"
    __table_args__ = (
        UniqueConstraint("role", "connection_id"),
        CheckConstraint(
            "(role IS NULL) <> (user_id IS NULL)",
            name="ck_connection_access_role_or_user",
        ),
        Index(
            "ix_connection_access_user_id_connection_id",
            "user_id",
            "connection_id",
            unique=True,
            postgresql_where=text("user_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    role: Mapped[str | None]
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE")
    )
    connection_id: Mapped[str] = mapped_column(ForeignKey("connections.id"))
    allowed_tables: Mapped[list[str] | None]  # NULL means all tables
    denied_columns: Mapped[list[str]] = mapped_column(
        server_default="{}"
    )  # "table.column"
    scan_limit: Mapped[int] = mapped_column(BigInteger)


class SchemaTable(Base):
    __tablename__ = "schema_tables"
    __table_args__ = (UniqueConstraint("connection_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    connection_id: Mapped[str] = mapped_column(ForeignKey("connections.id"))
    schema_name: Mapped[str]
    name: Mapped[str]
    description: Mapped[str]
    row_count_estimate: Mapped[int] = mapped_column(BigInteger)
    synced_at: Mapped[datetime]


class SchemaColumn(Base):
    __tablename__ = "schema_columns"

    id: Mapped[int] = mapped_column(primary_key=True)
    table_id: Mapped[int] = mapped_column(
        ForeignKey("schema_tables.id", ondelete="CASCADE")
    )
    name: Mapped[str]
    data_type: Mapped[str]
    is_primary_key: Mapped[bool]
    references: Mapped[str | None]  # "table.column"
    description: Mapped[str]
    ordinal: Mapped[int]


class GlossaryTerm(Base):
    __tablename__ = "glossary_terms"

    id: Mapped[int] = mapped_column(primary_key=True)
    connection_id: Mapped[str] = mapped_column(ForeignKey("connections.id"))
    term: Mapped[str]
    meaning_label: Mapped[str]
    detail: Mapped[str]
    tables: Mapped[list[str]]
    columns: Mapped[list[str]]
    sql_snippet: Mapped[str | None]


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (
        CheckConstraint(
            "status IN ('running', 'awaiting_clarification', 'awaiting_approval', 'answered', 'failed')",
            name="ck_conversations_status",
        ),
        Index(
            "ix_conversations_user_id_updated_at", "user_id", text("updated_at DESC")
        ),
        Index(
            "ix_conversations_search_doc",
            text("to_tsvector('english', search_doc)"),
            postgresql_using="gin",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=UUID_DEFAULT)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    connection_id: Mapped[str] = mapped_column(ForeignKey("connections.id"))
    title: Mapped[str | None]
    status: Mapped[str]
    turn: Mapped[int]
    pending: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    answer: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error: Mapped[str | None]
    search_doc: Mapped[str] = mapped_column(server_default="")
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())
    share_token: Mapped[str | None] = mapped_column(unique=True)
    # {"<turn>": {"chart": ChartSpec, "result_id": str, "sql": str, "sql_edited": true}}; every key optional.
    overrides: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (UniqueConstraint("conversation_id", "position"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE")
    )
    position: Mapped[int]
    role: Mapped[str]
    content: Mapped[Any] = mapped_column(JSONB)  # stored exactly as sent or returned


class AgentStep(Base):
    """One row per event, replayed on reconnect."""

    __tablename__ = "agent_steps"
    __table_args__ = (UniqueConstraint("conversation_id", "seq"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE")
    )
    turn: Mapped[int]
    seq: Mapped[int]
    event_type: Mapped[str]
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)


class QueryRun(Base):
    """The audit log: one row per checked or run query."""

    __tablename__ = "query_runs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('ok', 'rejected', 'needs_approval', 'queued', 'timeout', 'error')",
            name="ck_query_runs_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=UUID_DEFAULT)
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="SET NULL")
    )
    user_id: Mapped[uuid.UUID]
    connection_id: Mapped[str]
    sql: Mapped[str]
    final_sql: Mapped[str | None]
    sql_hash: Mapped[str]
    status: Mapped[str]
    rows_scanned_estimate: Mapped[int | None] = mapped_column(BigInteger)
    rows_returned: Mapped[int | None]
    truncated: Mapped[bool] = mapped_column(server_default=text("false"))
    duration_s: Mapped[float | None]
    result_id: Mapped[uuid.UUID | None] = mapped_column(unique=True)
    result_columns: Mapped[Any | None] = mapped_column(JSONB)
    result_rows: Mapped[Any | None] = mapped_column(JSONB)
    error: Mapped[str | None]
    approval_id: Mapped[uuid.UUID | None]
    tables: Mapped[list[str]] = mapped_column(server_default="{}")
    saved_query_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("saved_queries.id", ondelete="SET NULL")
    )
    report_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("reports.id", ondelete="SET NULL"))


class Approval(Base):
    __tablename__ = "approvals"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=UUID_DEFAULT)
    sql_hash: Mapped[str] = mapped_column(index=True)
    user_id: Mapped[uuid.UUID]
    connection_id: Mapped[str]
    approved_by: Mapped[uuid.UUID]


class UserScanLimit(Base):
    """The scan limit a user picked for themselves on one connection."""

    __tablename__ = "user_scan_limits"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    connection_id: Mapped[str] = mapped_column(ForeignKey("connections.id"), primary_key=True)
    scan_limit: Mapped[int] = mapped_column(BigInteger)


class SavedQuery(Base):
    __tablename__ = "saved_queries"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=UUID_DEFAULT)
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    connection_id: Mapped[str] = mapped_column(ForeignKey("connections.id"))
    question: Mapped[str]
    sql: Mapped[str]
    chart_spec: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())
    # The answer it was saved from, if any. The conversation may be gone.
    source_conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="SET NULL")
    )
    source_turn: Mapped[int | None]


class Feedback(Base):
    """A thumbs up or down on one turn's answer. Deleted along with its conversation."""

    __tablename__ = "feedback"
    __table_args__ = (
        CheckConstraint("rating IN ('up', 'down')", name="ck_feedback_rating"),
        CheckConstraint("status IN ('open', 'resolved')", name="ck_feedback_status"),
        UniqueConstraint("conversation_id", "turn", "user_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=UUID_DEFAULT)
    conversation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"))
    turn: Mapped[int]
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    rating: Mapped[str]
    comment: Mapped[str | None]
    status: Mapped[str] = mapped_column(server_default="open")
    resolved_by: Mapped[uuid.UUID | None]
    resolution: Mapped[str | None]


class VerifiedExample(Base):
    """A question and its SQL that an admin approved. These go into the system prompt."""

    __tablename__ = "verified_examples"
    __table_args__ = (
        CheckConstraint("source IN ('feedback', 'saved_query', 'manual')", name="ck_verified_examples_source"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    connection_id: Mapped[str] = mapped_column(ForeignKey("connections.id"))
    question: Mapped[str]
    sql: Mapped[str]
    tables: Mapped[list[str]]
    source: Mapped[str]
    approved_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))


class Dashboard(Base):
    """A named page of reports on one connection. Only its owner changes it."""

    __tablename__ = "dashboards"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=UUID_DEFAULT)
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    connection_id: Mapped[str] = mapped_column(ForeignKey("connections.id"))
    name: Mapped[str]
    folder: Mapped[str] = mapped_column(server_default="")
    schedule: Mapped[str | None]  # 5-field cron in settings.app_timezone; NULL means refreshed by hand
    insights_on: Mapped[bool] = mapped_column(server_default=text("true"))
    next_refresh_at: Mapped[datetime | None]
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())


class DashboardShare(Base):
    """A person who may view a dashboard and comment on its reports."""

    __tablename__ = "dashboard_shares"

    dashboard_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("dashboards.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)


class Report(Base):
    """A saved query on a dashboard, with its chart, its place in the grid and its latest result."""

    __tablename__ = "reports"
    __table_args__ = (
        CheckConstraint("refresh_mode IN ('with_dashboard', 'manual')", name="ck_reports_refresh_mode"),
        CheckConstraint("status IN ('new', 'refreshing', 'ok', 'needs_approval', 'failed')", name="ck_reports_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=UUID_DEFAULT)
    dashboard_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("dashboards.id", ondelete="CASCADE"))
    saved_query_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("saved_queries.id", ondelete="RESTRICT"))
    name: Mapped[str]
    chart_spec: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    grid: Mapped[dict[str, int]] = mapped_column(JSONB)  # {"x", "y", "w", "h"} in grid cells
    refresh_mode: Mapped[str] = mapped_column(server_default="with_dashboard")
    status: Mapped[str] = mapped_column(server_default="new")
    status_detail: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    last_run_id: Mapped[uuid.UUID | None]  # a query_runs id, without a foreign key
    last_result_id: Mapped[uuid.UUID | None]
    last_refreshed_at: Mapped[datetime | None]
    refresh_started_at: Mapped[datetime | None]
    insight: Mapped[str | None]


class ReportComment(Base):
    __tablename__ = "report_comments"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=UUID_DEFAULT)
    report_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("reports.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    body: Mapped[str]

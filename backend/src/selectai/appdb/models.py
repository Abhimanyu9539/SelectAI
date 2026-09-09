"""The 11 phase-1 app tables. migrations/versions/0001_phase1.py creates them; keep the two in step."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, Text, UniqueConstraint, func, text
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
    __table_args__ = (CheckConstraint("role IN ('admin', 'staff')", name="ck_users_role"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=UUID_DEFAULT)
    email: Mapped[str] = mapped_column(unique=True)
    name: Mapped[str]
    password_hash: Mapped[str]
    role: Mapped[str]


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
    __tablename__ = "connection_access"
    __table_args__ = (UniqueConstraint("role", "connection_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    role: Mapped[str]
    connection_id: Mapped[str] = mapped_column(ForeignKey("connections.id"))
    allowed_tables: Mapped[list[str] | None]  # NULL means all tables
    denied_columns: Mapped[list[str]] = mapped_column(server_default="{}")  # "table.column"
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
    table_id: Mapped[int] = mapped_column(ForeignKey("schema_tables.id", ondelete="CASCADE"))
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
        Index("ix_conversations_user_id_updated_at", "user_id", text("updated_at DESC")),
        Index("ix_conversations_search_doc", text("to_tsvector('english', search_doc)"), postgresql_using="gin"),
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


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (UniqueConstraint("conversation_id", "position"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    conversation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"))
    position: Mapped[int]
    role: Mapped[str]
    content: Mapped[Any] = mapped_column(JSONB)  # stored exactly as sent or returned


class AgentStep(Base):
    """One row per event, replayed on reconnect."""

    __tablename__ = "agent_steps"
    __table_args__ = (UniqueConstraint("conversation_id", "seq"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    conversation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"))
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


class Approval(Base):
    __tablename__ = "approvals"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=UUID_DEFAULT)
    sql_hash: Mapped[str] = mapped_column(index=True)
    user_id: Mapped[uuid.UUID]
    connection_id: Mapped[str]
    approved_by: Mapped[uuid.UUID]

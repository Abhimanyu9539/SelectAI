"""The databases the user's role can ask about, with a few example questions for each. Admins connect and change them."""

import asyncio
from functools import lru_cache
from typing import Annotated, Literal

import yaml
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from selectai.api.deps import SignedIn, get_session, require_admin
from selectai.appdb.models import Connection, SchemaColumn, SchemaTable
from selectai.catalog.sync import sync_schema
from selectai.connections.registry import (
    ConnectionInfo,
    NoAccess,
    UnknownConnection,
    create_connection,
    get_connection,
    get_policy,
    get_target_url,
    update_connection,
)
from selectai.connections.verify import ConnectFailed, NotReadOnly, verify_read_only
from selectai.synth.descriptions import SCHEMA_DIR

router = APIRouter(prefix="/connections", tags=["connections"])

Session = Annotated[AsyncSession, Depends(get_session)]
ADMIN_ONLY = [Depends(require_admin)]

SUGGESTIONS_PATH = SCHEMA_DIR / "suggestions.yaml"
UNKNOWN_CONNECTION = "That database isn't available."
CAN_CHANGE_DATA = "This login can change data. Connect with a read-only login."


class NewConnection(BaseModel):
    name: str = Field(min_length=1)
    engine: Literal["postgresql"]
    url: str


class ConnectionChange(BaseModel):
    name: str | None = Field(None, min_length=1)
    url: str | None = None
    status: Literal["ok", "disabled"] | None = None


@lru_cache
def load_suggestions() -> dict[str, list[str]]:
    """Connection id -> example questions shown on the empty Ask page."""
    return yaml.safe_load(SUGGESTIONS_PATH.read_text(encoding="utf-8"))


@router.get("")
async def list_connections(request: Request, user: SignedIn) -> list[dict]:
    """Only connections the user or their role has access to; table_count counts the tables they may see.

    Staff don't see a connection that is turned off. Admins also get when its schema was last read and how fast it
    scans.
    """
    suggestions = load_suggestions()
    out = []
    async with request.app.state.session_factory() as session:
        connections = (await session.scalars(select(Connection).order_by(Connection.id))).all()
        for c in connections:
            if c.status == "disabled" and user.role != "admin":
                continue
            try:
                policy = await get_policy(session, user.id, user.role, c.id)
            except NoAccess:
                continue
            tables = (
                await session.execute(
                    select(SchemaTable.name, SchemaTable.synced_at).where(SchemaTable.connection_id == c.id)
                )
            ).all()
            visible = [name for name, _ in tables if policy.allowed_tables is None or name in policy.allowed_tables]
            entry = {
                "id": c.id,
                "name": c.name,
                "engine": c.engine,
                "status": c.status,
                "table_count": len(visible),
                "suggestions": suggestions.get(c.id, []),
            }
            if user.role == "admin":
                entry["last_synced_at"] = max((synced_at for _, synced_at in tables), default=None)
                entry["rows_per_second"] = c.rows_per_second
            out.append(entry)
    return out


@router.post("", status_code=201, dependencies=ADMIN_ONLY)
async def connect(body: NewConnection, request: Request, session: Session) -> dict:
    """Check that the login can only read, store the connection and read its schema."""
    await _verify(body.url, body.engine)
    id = await create_connection(session, body.name, body.engine, body.url, request.app.state.settings)
    return {"id": id, "table_count": await sync_schema(session, id, body.url)}


@router.patch("/{connection_id}", dependencies=ADMIN_ONLY)
async def change_connection(connection_id: str, body: ConnectionChange, request: Request, session: Session) -> dict:
    """Rename it, turn it off or on, or give it a new URL, which is checked like a new connection's."""
    connection = await _connection(session, connection_id)
    if body.url is not None:
        await _verify(body.url, connection.engine)
    await update_connection(
        session, connection_id, request.app.state.settings, name=body.name, url=body.url, status=body.status
    )
    return {"id": connection_id}


@router.post("/{connection_id}/sync-schema", dependencies=ADMIN_ONLY)
async def sync(connection_id: str, request: Request, session: Session) -> dict:
    """Read the tables and columns again, after the database changed."""
    await _connection(session, connection_id)
    key = request.app.state.settings.fernet_key.get_secret_value()
    url = await get_target_url(session, connection_id, key)
    return {"table_count": await sync_schema(session, connection_id, url)}


@router.get("/{connection_id}/schema", dependencies=ADMIN_ONLY)
async def schema(connection_id: str, session: Session) -> list[dict]:
    """Every table with its columns, for the admin forms. Tables by name, columns in the table's order."""
    await _connection(session, connection_id)
    rows = await session.execute(
        select(SchemaTable.name, SchemaColumn.name)
        .join(SchemaColumn, SchemaColumn.table_id == SchemaTable.id)
        .where(SchemaTable.connection_id == connection_id)
        .order_by(SchemaColumn.ordinal)
    )
    tables: dict[str, list[str]] = {}
    for table, column in rows:
        tables.setdefault(table, []).append(column)
    # Sorted here, not in SQL: the database's collation would put "coils" before "coil_scrap".
    return [{"name": name, "columns": columns} for name, columns in sorted(tables.items())]


async def _connection(session: AsyncSession, id: str) -> ConnectionInfo:
    try:
        return await get_connection(session, id)
    except UnknownConnection:
        raise HTTPException(404, UNKNOWN_CONNECTION) from None


async def _verify(url: str, engine: str) -> None:
    try:
        await asyncio.to_thread(verify_read_only, url, engine)
    except NotReadOnly:
        raise HTTPException(422, CAN_CHANGE_DATA) from None
    except ConnectFailed as e:
        raise HTTPException(422, f"Couldn't connect: {e}") from None

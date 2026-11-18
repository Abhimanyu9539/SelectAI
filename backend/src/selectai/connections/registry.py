"""The target databases the app can query, and what each role or user may see in them."""

import uuid
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import delete, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from selectai.appdb.accounts import ROLES
from selectai.appdb.models import Connection, ConnectionAccess, UserScanLimit
from selectai.config import Settings
from selectai.connections.crypto import decrypt_url, encrypt_url

# (id, name, the settings field with its read-only URL). The app never stores the admin URLs.
TARGETS = [
    ("plant_db", "PLANT_DB", "plant_db_ro_url"),
    ("quality_db", "QUALITY_DB", "quality_db_ro_url"),
]


@dataclass(frozen=True)
class ConnectionInfo:
    """A connection without its URL, so it is safe to log or pass around."""

    id: str
    name: str
    engine: str
    dialect: Literal["postgres"]
    rows_per_second: float | None


@dataclass(frozen=True)
class AccessPolicy:
    allowed_tables: frozenset[str] | None  # None means all tables
    denied_columns: frozenset[str]  # "table.column"
    scan_limit: int


class UnknownConnection(LookupError):
    """No such connection, or no access row for this role on it."""


class NoAccess(UnknownConnection):
    """Neither the user nor their role has an access row on the connection."""


async def seed_connections(session: AsyncSession, settings: Settings) -> None:
    """Upsert both connections, and open access for admin and staff on each. Safe to run again."""
    key = settings.fernet_key.get_secret_value()
    for conn_id, name, url_field in TARGETS:
        conn = {
            "name": name,
            "engine": "postgresql",
            "dialect": "postgres",
            "encrypted_url": encrypt_url(getattr(settings, url_field), key),
        }
        await session.execute(
            insert(Connection).values(id=conn_id, **conn).on_conflict_do_update(index_elements=["id"], set_=conn)
        )
        for role in ROLES:
            access = {"allowed_tables": None, "denied_columns": [], "scan_limit": settings.default_scan_limit}
            await session.execute(
                insert(ConnectionAccess)
                .values(role=role, connection_id=conn_id, **access)
                .on_conflict_do_update(index_elements=["role", "connection_id"], set_=access)
            )
    await session.commit()


async def get_connection(session: AsyncSession, id: str) -> ConnectionInfo:
    row = await _connection_row(session, id)
    return ConnectionInfo(row.id, row.name, row.engine, row.dialect, row.rows_per_second)


async def list_connections(session: AsyncSession) -> list[ConnectionInfo]:
    rows = await session.scalars(select(Connection).order_by(Connection.id))
    return [ConnectionInfo(r.id, r.name, r.engine, r.dialect, r.rows_per_second) for r in rows]


async def get_target_url(session: AsyncSession, id: str, fernet_key: str) -> str:
    return decrypt_url((await _connection_row(session, id)).encrypted_url, fernet_key)


async def get_policy(session: AsyncSession, user_id: uuid.UUID, role: str, connection_id: str) -> AccessPolicy:
    """The user's own access row if there is one, else the role's. Raises NoAccess with neither.

    The row's scan_limit is the ceiling: the user's own limit, when they picked one, applies up to it.
    """
    row = await _access_row(session, user_id, role, connection_id)
    own_limit = await session.scalar(
        select(UserScanLimit.scan_limit).where(
            UserScanLimit.user_id == user_id, UserScanLimit.connection_id == connection_id
        )
    )
    scan_limit = row.scan_limit if own_limit is None else min(own_limit, row.scan_limit)
    allowed = None if row.allowed_tables is None else frozenset(row.allowed_tables)
    return AccessPolicy(allowed, frozenset(row.denied_columns), scan_limit)


async def get_ceiling(session: AsyncSession, user_id: uuid.UUID, role: str, connection_id: str) -> int:
    """The highest scan limit the user may pick. Raises NoAccess without an access row."""
    return (await _access_row(session, user_id, role, connection_id)).scan_limit


async def set_user_scan_limit(
    session: AsyncSession, user_id: uuid.UUID, connection_id: str, scan_limit: int | None
) -> None:
    """The user's own scan limit on the connection. None removes it, so the ceiling applies."""
    if scan_limit is None:
        await session.execute(
            delete(UserScanLimit).where(UserScanLimit.user_id == user_id, UserScanLimit.connection_id == connection_id)
        )
    else:
        await session.execute(
            insert(UserScanLimit)
            .values(user_id=user_id, connection_id=connection_id, scan_limit=scan_limit)
            .on_conflict_do_update(index_elements=["user_id", "connection_id"], set_={"scan_limit": scan_limit})
        )
    await session.commit()


async def set_scan_limit(session: AsyncSession, role: str, connection_id: str, rows: int) -> None:
    result = await session.execute(
        update(ConnectionAccess)
        .where(ConnectionAccess.role == role, ConnectionAccess.connection_id == connection_id)
        .values(scan_limit=rows)
    )
    if result.rowcount == 0:
        raise UnknownConnection(f"no access for role {role!r} on connection {connection_id!r}")
    await session.commit()


async def _access_row(session: AsyncSession, user_id: uuid.UUID, role: str, connection_id: str) -> ConnectionAccess:
    row = await session.scalar(
        select(ConnectionAccess)
        .where(
            ConnectionAccess.connection_id == connection_id,
            or_(ConnectionAccess.user_id == user_id, ConnectionAccess.role == role),
        )
        .order_by(ConnectionAccess.user_id.is_(None))  # the user's own row first
        .limit(1)
    )
    if row is None:
        raise NoAccess(f"no access for user {user_id} or role {role!r} on connection {connection_id!r}")
    return row


async def _connection_row(session: AsyncSession, id: str) -> Connection:
    row = await session.get(Connection, id)
    if row is None:
        raise UnknownConnection(f"unknown connection {id!r}")
    return row

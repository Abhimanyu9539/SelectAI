"""The target databases the app can query, and what each role or user may see in them."""

import re
import uuid
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field, model_validator
from sqlalchemy import delete, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from selectai.appdb.accounts import ROLES
from selectai.appdb.models import Connection, ConnectionAccess, User, UserScanLimit
from selectai.config import Settings
from selectai.connections.crypto import decrypt_url, encrypt_url

# (id, name, the settings field with its read-only URL). The app never stores the admin URLs.
TARGETS = [
    ("plant_db", "PLANT_DB", "plant_db_ro_url"),
    ("quality_db", "QUALITY_DB", "quality_db_ro_url"),
]

# Scan-limit ceilings, and a user's own limit, stay within these bounds.
MIN_SCAN_LIMIT = 1_000
MAX_SCAN_LIMIT = 1_000_000_000


@dataclass(frozen=True)
class ConnectionInfo:
    """A connection without its URL, so it is safe to log or pass around."""

    id: str
    name: str
    engine: str
    dialect: Literal["postgres"]
    rows_per_second: float | None
    status: str = "ok"  # or "disabled"


@dataclass(frozen=True)
class AccessPolicy:
    allowed_tables: frozenset[str] | None  # None means all tables
    denied_columns: frozenset[str]  # "table.column"
    scan_limit: int


class UnknownConnection(LookupError):
    """No such connection, or no access row for this role on it."""


class NoAccess(UnknownConnection):
    """Neither the user nor their role has an access row on the connection."""


class AccessIn(BaseModel):
    """An access row as an admin sets it: for exactly one of a role or a user."""

    connection_id: str
    role: Literal["admin", "staff"] | None = None
    user_id: uuid.UUID | None = None
    allowed_tables: list[str] | None  # None means all tables
    denied_columns: list[str]  # "table.column"
    scan_limit: int = Field(ge=MIN_SCAN_LIMIT, le=MAX_SCAN_LIMIT)  # the ceiling

    @model_validator(mode="after")
    def _role_or_user(self) -> "AccessIn":
        if (self.role is None) == (self.user_id is None):
            raise ValueError("Give either a role or a user.")
        return self


class AccessRow(BaseModel):
    id: int
    connection_id: str
    role: str | None
    user_id: uuid.UUID | None
    user_email: str | None
    allowed_tables: list[str] | None
    denied_columns: list[str]
    scan_limit: int


async def seed_connections(session: AsyncSession, settings: Settings) -> None:
    """Upsert both connections, and open each to admin and staff where they have no access row yet.

    Every backend container runs this when it starts, so access that an admin has set is left as it is.
    """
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
                .on_conflict_do_nothing(index_elements=["role", "connection_id"])
            )
    await session.commit()


async def get_connection(session: AsyncSession, id: str) -> ConnectionInfo:
    row = await _connection_row(session, id)
    return ConnectionInfo(row.id, row.name, row.engine, row.dialect, row.rows_per_second, row.status)


async def list_connections(session: AsyncSession) -> list[ConnectionInfo]:
    rows = await session.scalars(select(Connection).order_by(Connection.id))
    return [ConnectionInfo(r.id, r.name, r.engine, r.dialect, r.rows_per_second, r.status) for r in rows]


async def create_connection(session: AsyncSession, name: str, engine: str, url: str, settings: Settings) -> str:
    """Store a new connection, open to admins only: staff get nothing until an admin grants it. Returns its id.

    The id is the name in lower case with each run of other characters turned into "_", and a number added
    when that id is taken.
    """
    base = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "connection"
    id, n = base, 1
    while await session.get(Connection, id) is not None:
        n += 1
        id = f"{base}_{n}"
    session.add(
        Connection(
            id=id,
            name=name,
            engine=engine,
            dialect="postgres",
            encrypted_url=encrypt_url(url, settings.fernet_key.get_secret_value()),
        )
    )
    session.add(
        ConnectionAccess(
            role="admin",
            connection_id=id,
            allowed_tables=None,
            denied_columns=[],
            scan_limit=settings.default_scan_limit,
        )
    )
    await session.commit()
    return id


async def update_connection(
    session: AsyncSession,
    id: str,
    settings: Settings,
    *,
    name: str | None = None,
    url: str | None = None,
    status: Literal["ok", "disabled"] | None = None,
) -> None:
    """Change what is given. Raises UnknownConnection for an unknown id."""
    row = await _connection_row(session, id)
    if name is not None:
        row.name = name
    if url is not None:
        row.encrypted_url = encrypt_url(url, settings.fernet_key.get_secret_value())
    if status is not None:
        row.status = status
    await session.commit()


async def get_target_url(session: AsyncSession, id: str, fernet_key: str) -> str:
    return decrypt_url((await _connection_row(session, id)).encrypted_url, fernet_key)


async def get_policy(session: AsyncSession, user_id: uuid.UUID, role: str, connection_id: str) -> AccessPolicy:
    """The user's own access row if there is one, else the role's. Raises NoAccess with neither.

    The row's scan_limit is the ceiling: the user's own limit, when they picked one, applies up to it.
    """
    row = await _access_row(session, user_id, role, connection_id)
    own_limit = await get_user_scan_limit(session, user_id, connection_id)
    scan_limit = row.scan_limit if own_limit is None else min(own_limit, row.scan_limit)
    allowed = None if row.allowed_tables is None else frozenset(row.allowed_tables)
    return AccessPolicy(allowed, frozenset(row.denied_columns), scan_limit)


async def get_ceiling(session: AsyncSession, user_id: uuid.UUID, role: str, connection_id: str) -> int:
    """The highest scan limit the user may pick. Raises NoAccess without an access row."""
    return (await _access_row(session, user_id, role, connection_id)).scan_limit


async def get_user_scan_limit(session: AsyncSession, user_id: uuid.UUID, connection_id: str) -> int | None:
    """The limit the user picked on the connection, or None when they haven't picked one."""
    return await session.scalar(
        select(UserScanLimit.scan_limit).where(
            UserScanLimit.user_id == user_id, UserScanLimit.connection_id == connection_id
        )
    )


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


async def list_access(session: AsyncSession, connection_id: str) -> list[AccessRow]:
    """The connection's access rows: role rows first, then user rows by email."""
    rows = await session.execute(
        _with_email()
        .where(ConnectionAccess.connection_id == connection_id)
        .order_by(ConnectionAccess.user_id.is_not(None), ConnectionAccess.role, User.email)
    )
    return [_access_view(access, email) for access, email in rows]


async def upsert_access(session: AsyncSession, row: AccessIn) -> AccessRow:
    """Create the role's or the user's row on the connection, or replace it.

    Raises UnknownConnection for an unknown connection and LookupError for an unknown user.
    """
    await _connection_row(session, row.connection_id)
    if row.user_id is not None and await session.get(User, row.user_id) is None:
        raise LookupError(f"no user with id {row.user_id}")
    values = row.model_dump(include={"allowed_tables", "denied_columns", "scan_limit"})
    stmt = insert(ConnectionAccess).values(
        connection_id=row.connection_id, role=row.role, user_id=row.user_id, **values
    )
    if row.role is not None:
        stmt = stmt.on_conflict_do_update(index_elements=["role", "connection_id"], set_=values)
    else:
        stmt = stmt.on_conflict_do_update(
            index_elements=["user_id", "connection_id"], index_where=ConnectionAccess.user_id.is_not(None), set_=values
        )
    access_id = await session.scalar(stmt.returning(ConnectionAccess.id))
    await session.commit()
    access, email = (
        await session.execute(
            _with_email().where(ConnectionAccess.id == access_id).execution_options(populate_existing=True)
        )
    ).one()
    return _access_view(access, email)


async def delete_access(session: AsyncSession, access_id: int) -> None:
    """Delete a user's row, so their role's row applies again.

    Raises LookupError for an unknown row, and ValueError for a role row: those can only be restricted.
    """
    access = await session.get(ConnectionAccess, access_id)
    if access is None:
        raise LookupError(f"no access row {access_id}")
    if access.user_id is None:
        raise ValueError("Role rows can't be deleted; restrict them instead.")
    await session.delete(access)
    await session.commit()


def _with_email():
    return select(ConnectionAccess, User.email).outerjoin(User, User.id == ConnectionAccess.user_id)


def _access_view(access: ConnectionAccess, email: str | None) -> AccessRow:
    return AccessRow(
        id=access.id,
        connection_id=access.connection_id,
        role=access.role,
        user_id=access.user_id,
        user_email=email,
        allowed_tables=access.allowed_tables,
        denied_columns=access.denied_columns,
        scan_limit=access.scan_limit,
    )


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

"""Admin only: who may see which tables and columns on a connection, and their scan-limit ceiling."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from selectai.api.deps import get_session, require_admin
from selectai.catalog.catalog import unknown_names
from selectai.connections.registry import (
    AccessIn,
    AccessRow,
    UnknownConnection,
    delete_access,
    list_access,
    upsert_access,
)

router = APIRouter(prefix="/access", tags=["access"], dependencies=[Depends(require_admin)])

Session = Annotated[AsyncSession, Depends(get_session)]


@router.get("")
async def get_access(connection_id: str, session: Session) -> list[AccessRow]:
    return await list_access(session, connection_id)


@router.put("")
async def put_access(body: AccessIn, session: Session) -> AccessRow:
    unknown = await unknown_names(session, body.connection_id, body.allowed_tables or [], body.denied_columns)
    if unknown:
        raise HTTPException(422, f"Not in this database: {', '.join(unknown)}")
    try:
        return await upsert_access(session, body)
    except UnknownConnection as e:
        raise HTTPException(404, "That database isn't available.") from e
    except LookupError as e:
        raise HTTPException(404, "User not found.") from e


@router.delete("/{access_id}", status_code=204)
async def remove_access(access_id: int, session: Session) -> None:
    try:
        await delete_access(session, access_id)
    except LookupError as e:
        raise HTTPException(404, "Access row not found.") from e
    except ValueError as e:
        raise HTTPException(409, str(e)) from e

"""Settings › Guardrails, for everyone: the fixed guardrails, and each user's own scan limit up to their ceiling."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from selectai.api.deps import CurrentUser, SignedIn, get_session
from selectai.config import Settings
from selectai.connections.registry import (
    MIN_SCAN_LIMIT,
    NoAccess,
    get_ceiling,
    get_user_scan_limit,
    list_connections,
    set_user_scan_limit,
)

router = APIRouter(prefix="/settings", tags=["settings"])

Session = Annotated[AsyncSession, Depends(get_session)]
NO_ACCESS = "You don't have access to this database."


class LimitChange(BaseModel):
    connection_id: str
    scan_limit: int | None  # None goes back to the ceiling


@router.get("/guardrails")
async def get_guardrails(request: Request, user: SignedIn, session: Session) -> dict:
    return await _guardrails(request.app.state.settings, session, user)


@router.put("/guardrails")
async def put_guardrails(body: LimitChange, request: Request, user: SignedIn, session: Session) -> dict:
    try:
        ceiling = await get_ceiling(session, user.id, user.role, body.connection_id)
    except NoAccess as e:
        raise HTTPException(403, NO_ACCESS) from e
    if body.scan_limit is not None and not MIN_SCAN_LIMIT <= body.scan_limit <= ceiling:
        raise HTTPException(422, f"Pick a limit between {MIN_SCAN_LIMIT:,} and {ceiling:,}.")
    await set_user_scan_limit(session, user.id, body.connection_id, body.scan_limit)
    return await _guardrails(request.app.state.settings, session, user)


async def _guardrails(settings: Settings, session: AsyncSession, user: CurrentUser) -> dict:
    """The fixed guardrails, and the ceiling, own limit and effective limit on each connection the user can access."""
    connections = []
    for c in await list_connections(session):
        try:
            ceiling = await get_ceiling(session, user.id, user.role, c.id)
        except NoAccess:
            continue
        my_limit = await get_user_scan_limit(session, user.id, c.id)
        effective = ceiling if my_limit is None else min(my_limit, ceiling)
        connections.append(
            {"connection_id": c.id, "name": c.name, "ceiling": ceiling, "my_limit": my_limit, "effective": effective}
        )
    return {
        "fixed": {
            "row_cap": settings.row_cap,
            "normal_timeout_s": settings.normal_timeout_s,
            "approved_timeout_s": settings.approved_timeout_s,
            "preview_rows": settings.preview_rows,
        },
        "connections": connections,
    }

"""What the routes share: the database session, the signed-in user, today's date and a turn's tool context."""

import uuid
from collections.abc import AsyncIterator
from datetime import date
from typing import Annotated, Literal

from fastapi import Cookie, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from selectai.agent.store import ConversationRow
from selectai.agent.tools import ToolContext
from selectai.appdb.models import User
from selectai.auth.sessions import read_session_token
from selectai.catalog.catalog import load_catalog
from selectai.config import Settings
from selectai.connections.registry import get_connection, get_policy
from selectai.query.service import QueryContext

SESSION_COOKIE = "selectai_session"
NOT_FOUND = "Conversation not found."


class CurrentUser(BaseModel):
    id: uuid.UUID
    email: str
    name: str
    role: Literal["admin", "staff"]


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.session_factory() as session:
        yield session


async def get_current_user(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
    token: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
) -> CurrentUser:
    """The user in the session cookie. 401 if it is missing, invalid or expired, or the user is gone or disabled."""
    settings: Settings = request.app.state.settings
    user_id = None
    if token:
        user_id = read_session_token(
            token,
            settings.session_secret.get_secret_value(),
            settings.session_max_age_s,
        )
    user = await session.get(User, user_id) if user_id else None
    if user is None or not user.is_active:
        raise HTTPException(401, "Sign in to continue.")
    return CurrentUser(id=user.id, email=user.email, name=user.name, role=user.role)


SignedIn = Annotated[CurrentUser, Depends(get_current_user)]


def require_admin(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    """The signed-in user if they are an admin. 403 for staff."""
    if user.role != "admin":
        raise HTTPException(403, "Only admins can do this.")
    return user


async def owned_conversation(app_state, user: CurrentUser, conversation_id: uuid.UUID) -> ConversationRow:
    """The user's conversation. 404 if it doesn't exist or is someone else's, so its existence isn't revealed."""
    row = await app_state.store.get(conversation_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(404, NOT_FOUND)
    return row


def today_for(settings: Settings) -> date:
    return settings.fixed_today or date.today()


async def build_tool_context(
    app_state,
    user: CurrentUser,
    connection_id: str,
    conversation_id: uuid.UUID | None,
) -> ToolContext:
    """The context a turn's tools run in: the connection, the role's policy and the catalog it may see.

    Raises UnknownConnection when the connection doesn't exist, and NoAccess when neither the user nor their role
    has access to it.
    """
    async with app_state.session_factory() as session:
        connection = await get_connection(session, connection_id)
        policy = await get_policy(session, user.id, user.role, connection_id)
        catalog = await load_catalog(session, connection_id, policy)
    query = QueryContext(
        user_id=user.id,
        role=user.role,
        connection=connection,
        catalog=catalog,
        policy=policy,
        conversation_id=conversation_id,
    )
    return ToolContext(query, app_state.query_service)

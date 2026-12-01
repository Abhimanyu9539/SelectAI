"""Admins list, create and change users, and reset their passwords. Anyone signed in can look people up to share with."""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from selectai.api.deps import get_current_user, get_session, require_admin
from selectai.appdb.accounts import EmailTaken, count_active_admins, create_user, set_password, update_user
from selectai.appdb.models import User

router = APIRouter(prefix="/users", tags=["users"], dependencies=[Depends(require_admin)])
lookup_router = APIRouter(prefix="/users", tags=["users"], dependencies=[Depends(get_current_user)])

Session = Annotated[AsyncSession, Depends(get_session)]
NOT_FOUND = "User not found."
LAST_ADMIN = "Select AI needs at least one active admin."
MIN_SEARCH = 2  # characters
MAX_FOUND = 20


class UserView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    name: str
    role: str
    is_active: bool
    created_at: datetime


class FoundUser(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    email: str


class NewUser(BaseModel):
    email: str
    name: str
    role: str
    password: str


class UserChange(BaseModel):
    name: str | None = None
    role: str | None = None
    is_active: bool | None = None


class NewPassword(BaseModel):
    password: str


@lookup_router.get("/lookup")
async def look_up(session: Session, q: str = "") -> list[FoundUser]:
    """The active users whose name or email contains q, by name."""
    q = q.strip()
    if len(q) < MIN_SEARCH:
        return []
    matches = or_(User.name.icontains(q, autoescape=True), User.email.icontains(q, autoescape=True))
    query = select(User).where(User.is_active, matches).order_by(User.name, User.email).limit(MAX_FOUND)
    return [FoundUser.model_validate(u) for u in await session.scalars(query)]


@router.get("")
async def list_users(session: Session) -> list[UserView]:
    users = await session.scalars(select(User).order_by(User.email))
    return [UserView.model_validate(u) for u in users]


@router.post("", status_code=201)
async def add_user(body: NewUser, session: Session) -> UserView:
    try:
        user = await create_user(session, body.email, body.name, body.role, body.password)
    except EmailTaken as e:
        raise HTTPException(409, str(e)) from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    return UserView.model_validate(user)


@router.patch("/{user_id}")
async def change_user(user_id: uuid.UUID, body: UserChange, session: Session) -> UserView:
    """409 when the change would leave no active admin, which covers an only admin demoting or disabling themselves."""
    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(404, NOT_FOUND)
    role = user.role if body.role is None else body.role
    is_active = user.is_active if body.is_active is None else body.is_active
    stops_being_admin = user.role == "admin" and user.is_active and not (role == "admin" and is_active)
    if stops_being_admin and await count_active_admins(session, excluding=user.id) == 0:
        raise HTTPException(409, LAST_ADMIN)
    try:
        user = await update_user(session, user_id, name=body.name, role=body.role, is_active=body.is_active)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    return UserView.model_validate(user)


@router.post("/{user_id}/password", status_code=204)
async def reset_password(user_id: uuid.UUID, body: NewPassword, session: Session) -> None:
    try:
        await set_password(session, user_id, body.password)
    except LookupError as e:
        raise HTTPException(404, NOT_FOUND) from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e

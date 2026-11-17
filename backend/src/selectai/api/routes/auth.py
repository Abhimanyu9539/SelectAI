"""Sign-in, sign-out and changing your own password. The session is a signed token in an HttpOnly cookie."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from selectai.api.deps import SESSION_COOKIE, CurrentUser, get_current_user, get_session
from selectai.appdb.accounts import authenticate, set_password
from selectai.auth.sessions import make_session_token
from selectai.config import Settings

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginBody(BaseModel):
    email: str
    password: str


class PasswordBody(BaseModel):
    current_password: str
    new_password: str


@router.post("/login")
async def login(
    body: LoginBody,
    request: Request,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> CurrentUser:
    user = await authenticate(session, body.email, body.password)
    if user is None:
        raise HTTPException(401, "Wrong email or password.")
    settings: Settings = request.app.state.settings
    response.set_cookie(
        SESSION_COOKIE,
        make_session_token(user.id, settings.session_secret.get_secret_value()),
        max_age=settings.session_max_age_s,
        path="/",
        httponly=True,
        samesite="lax",
    )
    return CurrentUser(id=user.id, email=user.email, name=user.name, role=user.role)


@router.post("/logout", status_code=204)
async def logout(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, samesite="lax")


@router.get("/me")
async def me(user: Annotated[CurrentUser, Depends(get_current_user)]) -> CurrentUser:
    return user


@router.post("/password", status_code=204)
async def change_password(
    body: PasswordBody,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> None:
    if await authenticate(session, user.email, body.current_password) is None:
        raise HTTPException(400, "Your current password is wrong.")
    try:
        await set_password(session, user.id, body.new_password)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e

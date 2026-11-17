"""Local accounts: password hashing, creating and changing users, signing in and changing passwords."""

import uuid

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from selectai.appdb.models import User

ROLES = ("admin", "staff")
MIN_PASSWORD_LENGTH = 10

_hasher = PasswordHasher()


class EmailTaken(ValueError):
    """A user with this email already exists."""


def hash_password(pw: str) -> str:
    return _hasher.hash(pw)


def verify_password(hash: str, pw: str) -> bool:
    try:
        return _hasher.verify(hash, pw)
    except VerificationError:
        return False


def validate_password(pw: str) -> None:
    """Raises ValueError when the password is too short."""
    if len(pw) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Use at least {MIN_PASSWORD_LENGTH} characters.")


async def create_user(session: AsyncSession, email: str, name: str, role: str, password: str) -> User:
    """Create and commit a user. Raises ValueError for an unknown role or a short password, EmailTaken for a taken
    email."""
    email = email.strip().lower()
    _check_role(role)
    validate_password(password)
    if await _find_by_email(session, email) is not None:
        raise EmailTaken(f"a user with email {email} already exists")

    user = User(email=email, name=name, role=role, password_hash=hash_password(password))
    session.add(user)
    await session.commit()
    await session.refresh(user)  # loads the server defaults: is_active and created_at
    return user


async def update_user(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    name: str | None = None,
    role: str | None = None,
    is_active: bool | None = None,
) -> User:
    """Change the fields given and commit. Raises LookupError for an unknown user, ValueError for an unknown role."""
    user = await session.get(User, user_id)
    if user is None:
        raise LookupError(f"no user with id {user_id}")
    if role is not None:
        _check_role(role)
        user.role = role
    if name is not None:
        user.name = name
    if is_active is not None:
        user.is_active = is_active
    await session.commit()
    return user


async def count_active_admins(session: AsyncSession, excluding: uuid.UUID | None = None) -> int:
    query = select(func.count()).select_from(User).where(User.role == "admin", User.is_active.is_(True))
    if excluding is not None:
        query = query.where(User.id != excluding)
    return await session.scalar(query)


async def authenticate(session: AsyncSession, email: str, password: str) -> User | None:
    """The active user with this email and password, or None."""
    user = await _find_by_email(session, email.strip().lower())
    if user is None or not user.is_active or not verify_password(user.password_hash, password):
        return None
    return user


async def set_password(session: AsyncSession, user_id: uuid.UUID, password: str) -> None:
    """Hash and commit a new password. Raises ValueError when it is too short, LookupError for an unknown user."""
    validate_password(password)
    result = await session.execute(update(User).where(User.id == user_id).values(password_hash=hash_password(password)))
    if result.rowcount == 0:
        raise LookupError(f"no user with id {user_id}")
    await session.commit()


def _check_role(role: str) -> None:
    if role not in ROLES:
        raise ValueError(f"role must be one of {', '.join(ROLES)}, not {role!r}")


async def _find_by_email(session: AsyncSession, email: str) -> User | None:
    return await session.scalar(select(User).where(User.email == email))

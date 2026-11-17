"""Local accounts: password hashing, creating users, signing in and changing passwords."""

import uuid

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from selectai.appdb.models import User

ROLES = ("admin", "staff")
MIN_PASSWORD_LENGTH = 10

_hasher = PasswordHasher()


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
    """Create and commit a user. Raises ValueError for an unknown role, a short password or a taken email."""
    email = email.strip().lower()
    if role not in ROLES:
        raise ValueError(f"role must be one of {', '.join(ROLES)}, not {role!r}")
    validate_password(password)
    if await _find_by_email(session, email) is not None:
        raise ValueError(f"a user with email {email} already exists")

    user = User(email=email, name=name, role=role, password_hash=hash_password(password))
    session.add(user)
    await session.commit()
    return user


async def authenticate(session: AsyncSession, email: str, password: str) -> User | None:
    """The active user with this email and password, or None."""
    user = await _find_by_email(session, email.strip().lower())
    if user is None or not user.is_active or not verify_password(user.password_hash, password):
        return None
    return user


async def set_password(session: AsyncSession, user_id: uuid.UUID, password: str) -> None:
    """Hash and commit a new password. Raises ValueError when it is too short."""
    validate_password(password)
    await session.execute(update(User).where(User.id == user_id).values(password_hash=hash_password(password)))
    await session.commit()


async def _find_by_email(session: AsyncSession, email: str) -> User | None:
    return await session.scalar(select(User).where(User.email == email))

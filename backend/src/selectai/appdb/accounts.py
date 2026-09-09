"""Local accounts: password hashing, creating users and signing in."""

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from sqlalchemy import select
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


async def create_user(session: AsyncSession, email: str, name: str, role: str, password: str) -> User:
    """Create and commit a user. Raises ValueError for an unknown role, a short password or a taken email."""
    email = email.strip().lower()
    if role not in ROLES:
        raise ValueError(f"role must be one of {', '.join(ROLES)}, not {role!r}")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"password must be at least {MIN_PASSWORD_LENGTH} characters")
    if await _find_by_email(session, email) is not None:
        raise ValueError(f"a user with email {email} already exists")

    user = User(email=email, name=name, role=role, password_hash=hash_password(password))
    session.add(user)
    await session.commit()
    return user


async def authenticate(session: AsyncSession, email: str, password: str) -> User | None:
    """The user with this email and password, or None."""
    user = await _find_by_email(session, email.strip().lower())
    if user is None or not verify_password(user.password_hash, password):
        return None
    return user


async def _find_by_email(session: AsyncSession, email: str) -> User | None:
    return await session.scalar(select(User).where(User.email == email))

"""Signed session tokens: the user's id plus a timestamp, signed with the session secret."""

from uuid import UUID

from itsdangerous import BadData, URLSafeTimedSerializer

SALT = "selectai-session"


def make_session_token(user_id: UUID, secret: str) -> str:
    return URLSafeTimedSerializer(secret, salt=SALT).dumps(str(user_id))


def read_session_token(token: str, secret: str, max_age_s: int) -> UUID | None:
    """The user id in the token, or None if the token is tampered with or older than max_age_s."""
    try:
        return UUID(URLSafeTimedSerializer(secret, salt=SALT).loads(token, max_age=max_age_s))
    except BadData:
        return None

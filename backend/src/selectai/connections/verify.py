"""Check that a login can only read before the app stores it."""

from typing import Literal

from sqlalchemy import create_engine, text
from sqlalchemy.exc import ArgumentError, DBAPIError

# True when the login can change data: a superuser, a role that can create roles or databases, a session that
# isn't read-only by default, or a grant to write to any table.
CAN_CHANGE_DATA_SQL = text("""
    SELECT rolsuper OR rolcreaterole OR rolcreatedb
           OR current_setting('default_transaction_read_only') <> 'on'
           OR EXISTS (
               SELECT 1 FROM information_schema.table_privileges
               WHERE grantee = current_user AND privilege_type IN ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE')
           )
    FROM pg_roles
    WHERE rolname = current_user
""")


class ConnectFailed(Exception):
    """The database couldn't be reached or refused the login. The message never contains the URL."""


class NotReadOnly(Exception):
    """The login can change data."""


def verify_read_only(url: str, engine: Literal["postgresql"]) -> None:
    """Sync: callers run it in a thread. Raises ConnectFailed or NotReadOnly."""
    try:
        db = create_engine(url, connect_args={"connect_timeout": 10})
    except ArgumentError:
        raise ConnectFailed("That isn't a database URL.") from None
    try:
        with db.connect() as conn:
            can_change_data = conn.execute(CAN_CHANGE_DATA_SQL).scalar_one()
    except DBAPIError as e:
        # The driver's own message, not SQLAlchemy's, whose last line is a link.
        raise ConnectFailed(str(e.orig).splitlines()[0]) from None
    finally:
        db.dispose()
    if can_change_data:
        raise NotReadOnly("This login can change data.")

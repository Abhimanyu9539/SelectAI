"""The context a query runs in: whose query it is, on which database, and what that user may see there."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from selectai.catalog.catalog import load_catalog
from selectai.connections.registry import get_connection, get_policy
from selectai.query.service import QueryContext


async def query_context_for(
    session: AsyncSession,
    user_id: uuid.UUID,
    role: str,
    connection_id: str,
    *,
    conversation_id: uuid.UUID | None = None,
    saved_query_id: uuid.UUID | None = None,
    report_id: uuid.UUID | None = None,
) -> QueryContext:
    """The user's access as it is now, with the catalog it lets them see. The ids say what the query is for.

    Raises UnknownConnection when the connection doesn't exist, and NoAccess when neither the user nor their role
    has access to it.
    """
    connection = await get_connection(session, connection_id)
    policy = await get_policy(session, user_id, role, connection_id)
    return QueryContext(
        user_id=user_id,
        role=role,
        connection=connection,
        catalog=await load_catalog(session, connection_id, policy),
        policy=policy,
        conversation_id=conversation_id,
        saved_query_id=saved_query_id,
        report_id=report_id,
    )

"""Reading a shared conversation. The link alone isn't enough: the viewer signs in, and their own access is checked."""

import uuid
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request, Response

from selectai.agent.store import ConversationRow
from selectai.api.deps import CurrentUser, SignedIn
from selectai.api.redact import redact_for
from selectai.api.routes.results import result_response
from selectai.api.views import current_result_id, shared_turn
from selectai.appdb.models import User
from selectai.connections.registry import NoAccess, get_connection, get_policy
from selectai.query.access import can_see_tables

# The path parameter is share_token, not token: get_current_user has a token parameter (its cookie), and FastAPI
# would read that one from the path too.
router = APIRouter(prefix="/shared", tags=["share"])

GONE = "This link was turned off or doesn't exist."
REFUSED = "You don't have access to the data in this answer."


@router.get("/{share_token}")
async def get_shared(share_token: str, request: Request, user: SignedIn) -> dict:
    """The answered turns, with what the owner changed on them."""
    state = request.app.state
    row, turns = await _shared_conversation(state, user, share_token)
    async with state.session_factory() as session:
        connection = await get_connection(session, row.connection_id)
        owner = await session.get(User, row.user_id)

    shown = []
    for turn in turns:
        result_id = current_result_id(row, turn["turn"], turn["answer"])
        query = await state.store.query_details(result_id) if result_id else None
        shown.append(shared_turn(row, turn, query))
    data = {"title": row.title, "connection_name": connection.name, "owner_name": owner.name, "turns": shown}
    return redact_for(user.role, data)


@router.get("/{share_token}/results/{result_id}", response_model=None)
async def get_shared_result(
    share_token: str,
    result_id: uuid.UUID,
    request: Request,
    user: SignedIn,
    format: Literal["json", "csv"] = "json",
) -> dict | Response:
    """Like GET /results/{result_id}, for the results of the shared conversation only."""
    state = request.app.state
    row, _ = await _shared_conversation(state, user, share_token)
    in_conversation = str(result_id) in await state.store.results_for(row.id)
    result = await state.results.get(str(result_id)) if in_conversation else None
    return result_response(result, format)


async def _shared_conversation(state, viewer: CurrentUser, token: str) -> tuple[ConversationRow, list[dict[str, Any]]]:
    """The conversation behind the link and its answered turns.

    404 if the link is off. 403 unless the viewer may see every table the conversation read.
    """
    row = await state.store.get_by_share_token(token)
    if row is None:
        raise HTTPException(404, GONE)
    try:
        async with state.session_factory() as session:
            policy = await get_policy(session, viewer.id, viewer.role, row.connection_id)
    except NoAccess:
        raise HTTPException(403, REFUSED) from None

    turns = await state.store.answered_turns(row.id)
    # The answers' own lists count too: runs from before tables were stored have none, and old runs are purged while
    # a conversation that is still in use stays. Without them, a restricted viewer would get in.
    tables = await state.store.tables_used(row.id)
    tables |= {table.lower() for turn in turns for table in turn["answer"]["answer"]["tables_used"]}
    if not can_see_tables(policy, tables):
        raise HTTPException(403, REFUSED)
    return row, turns

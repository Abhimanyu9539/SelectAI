"""Saving an answer: what a turn shows now becomes a saved query, to run again or to put on a dashboard."""

import uuid

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from selectai.agent.specs import ChartSpec, chart_problems
from selectai.agent.store import ConversationStore
from selectai.api.deps import NOT_FOUND as NO_CONVERSATION
from selectai.api.deps import CurrentUser
from selectai.api.routes.conversations import NO_ANSWER
from selectai.api.views import current_chart, current_result_id
from selectai.appdb.models import SavedQuery
from selectai.appdb.saved_queries import create_saved_query

NOTHING_TO_SAVE = "This answer has no query to save."


async def saved_query_from_turn(
    session: AsyncSession, store: ConversationStore, user: CurrentUser, conversation_id: uuid.UUID, turn: int
) -> SavedQuery:
    """Save what the turn shows now: the edited query and the changed chart, if there are any, without its highlight.

    404 if the conversation isn't the user's or the turn has no answer, and 409 if the answer has no query.
    """
    row = await store.get(conversation_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(404, NO_CONVERSATION)
    answered = next((t for t in await store.answered_turns(row.id) if t["turn"] == turn), None)
    if answered is None:
        raise HTTPException(404, NO_ANSWER)

    result_id = current_result_id(row, turn, answered["answer"])
    query = await store.query_details(result_id) if result_id else None
    if query is None:
        raise HTTPException(409, NOTHING_TO_SAVE)

    chart = current_chart(row, turn, answered["answer"])
    columns = (await store.results_for(row.id)).get(result_id, [])
    if chart is not None:
        # A later run can mark another point, and the note was written for this one.
        chart = {**chart, "highlight": None}
        if chart_problems(ChartSpec.model_validate(chart), columns):
            chart = None  # Select AI's pick, after an SQL edit changed the columns: the page can't draw it either.
    return await create_saved_query(
        session,
        user.id,
        row.connection_id,
        answered["question"],
        query["sql"],
        chart,
        source_conversation_id=row.id,
        source_turn=turn,
    )

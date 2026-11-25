"""Admin only: verified examples, written by hand or promoted from a rated answer or from the admin's saved query.

An example the parse check or the table check refuses gives 422 with the reason.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from selectai.api.deps import CurrentUser, get_session, require_admin
from selectai.api.routes.conversations import UNKNOWN_CONNECTION, Question
from selectai.api.routes.feedback import NOT_FOUND as NO_FEEDBACK
from selectai.api.routes.saved_queries import NOT_FOUND as NO_SAVED_QUERY
from selectai.api.views import current_result_id
from selectai.appdb.feedback import get_feedback
from selectai.appdb.saved_queries import get_saved_query
from selectai.catalog.examples import (
    ExampleRow,
    Source,
    create_example,
    delete_example,
    list_examples,
    update_example,
)
from selectai.connections.registry import UnknownConnection
from selectai.query.parse import QueryRejected

router = APIRouter(prefix="/verified-examples", tags=["verified examples"], dependencies=[Depends(require_admin)])

Session = Annotated[AsyncSession, Depends(get_session)]
Admin = Annotated[CurrentUser, Depends(require_admin)]
NOT_FOUND = "Verified example not found."
NO_SQL = "This answer has no SQL to promote."


class ExampleChange(BaseModel):
    question: Question
    sql: str


class NewExample(ExampleChange):
    connection_id: str


class Promote(BaseModel):
    """Corrections to what is promoted. Without them, the question and SQL are taken as they are."""

    question: Question | None = None
    sql: str | None = None


@router.get("")
async def get_examples(connection_id: str, session: Session) -> list[ExampleRow]:
    return await list_examples(session, connection_id)


@router.post("", status_code=201)
async def add_example(body: NewExample, admin: Admin, session: Session) -> ExampleRow:
    return await _create(session, admin, body.connection_id, body.question, body.sql, "manual")


@router.post("/from-feedback/{feedback_id}", status_code=201)
async def promote_answer(
    feedback_id: uuid.UUID, body: Promote, request: Request, admin: Admin, session: Session
) -> ExampleRow:
    """Promote a rated answer, with the SQL it shows now: the edited query, if there is one."""
    store = request.app.state.store
    feedback = await get_feedback(session, feedback_id)
    if feedback is None:
        raise HTTPException(404, NO_FEEDBACK)
    row = await store.get(feedback.conversation_id)
    turn = next(t for t in await store.answered_turns(row.id) if t["turn"] == feedback.turn)

    sql = body.sql
    if sql is None:
        result_id = current_result_id(row, feedback.turn, turn["answer"])
        query = await store.query_details(result_id) if result_id else None
        if query is None:
            raise HTTPException(409, NO_SQL)
        sql = query["sql"]
    return await _create(session, admin, row.connection_id, body.question or turn["question"], sql, "feedback")


@router.post("/from-saved-query/{saved_query_id}", status_code=201)
async def promote_saved_query(saved_query_id: uuid.UUID, body: Promote, admin: Admin, session: Session) -> ExampleRow:
    saved = await get_saved_query(session, saved_query_id)
    if saved is None or saved.owner_id != admin.id:
        raise HTTPException(404, NO_SAVED_QUERY)
    sql = saved.sql if body.sql is None else body.sql
    return await _create(session, admin, saved.connection_id, body.question or saved.question, sql, "saved_query")


@router.put("/{example_id}")
async def change_example(example_id: int, body: ExampleChange, admin: Admin, session: Session) -> ExampleRow:
    try:
        return await update_example(session, example_id, body.question, body.sql, admin.id)
    except LookupError as e:
        raise HTTPException(404, NOT_FOUND) from e
    except QueryRejected as e:
        raise HTTPException(422, e.message) from e


@router.delete("/{example_id}", status_code=204)
async def remove_example(example_id: int, session: Session) -> None:
    try:
        await delete_example(session, example_id)
    except LookupError as e:
        raise HTTPException(404, NOT_FOUND) from e


async def _create(
    session: AsyncSession, admin: CurrentUser, connection_id: str, question: str, sql: str, source: Source
) -> ExampleRow:
    try:
        return await create_example(session, connection_id, question, sql, source, admin.id)
    except UnknownConnection as e:
        raise HTTPException(404, UNKNOWN_CONNECTION) from e
    except QueryRejected as e:
        raise HTTPException(422, e.message) from e

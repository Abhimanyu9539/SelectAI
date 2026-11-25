"""Admin only: the business terms of a connection. A term with more than one meaning makes the agent ask which one."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from selectai.api.deps import get_session, require_admin
from selectai.catalog.catalog import unknown_names
from selectai.catalog.glossary import (
    GlossaryIn,
    MeaningExists,
    MeaningRow,
    TermRow,
    create_term,
    delete_term,
    list_terms,
    update_term,
)

router = APIRouter(prefix="/glossary", tags=["glossary"], dependencies=[Depends(require_admin)])

Session = Annotated[AsyncSession, Depends(get_session)]
NOT_FOUND = "Meaning not found."


@router.get("")
async def get_glossary(connection_id: str, session: Session) -> list[TermRow]:
    return await list_terms(session, connection_id)


@router.post("", status_code=201)
async def add_meaning(body: GlossaryIn, session: Session) -> MeaningRow:
    await _check_names(session, body)
    try:
        return await create_term(session, body)
    except MeaningExists as e:
        raise HTTPException(409, str(e)) from e


@router.put("/{meaning_id}")
async def change_meaning(meaning_id: int, body: GlossaryIn, session: Session) -> MeaningRow:
    await _check_names(session, body)
    try:
        return await update_term(session, meaning_id, body)
    except LookupError as e:
        raise HTTPException(404, NOT_FOUND) from e
    except MeaningExists as e:
        raise HTTPException(409, str(e)) from e


@router.delete("/{meaning_id}", status_code=204)
async def remove_meaning(meaning_id: int, session: Session) -> None:
    try:
        await delete_term(session, meaning_id)
    except LookupError as e:
        raise HTTPException(404, NOT_FOUND) from e


async def _check_names(session: AsyncSession, body: GlossaryIn) -> None:
    """422 for names that aren't in the database. This covers an unknown connection, where no name is known."""
    unknown = await unknown_names(session, body.connection_id, body.tables, body.columns)
    if unknown:
        raise HTTPException(422, f"Not in this database: {', '.join(unknown)}")

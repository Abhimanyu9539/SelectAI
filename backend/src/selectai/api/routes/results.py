"""A query result as JSON or as a CSV download. Only the user who ran the query may read it, and never its SQL."""

import uuid
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from sqlalchemy import select

from selectai.api.deps import SignedIn
from selectai.appdb.models import QueryRun
from selectai.query.results import QueryResult, to_csv

router = APIRouter(prefix="/results", tags=["results"])

# Also for another user's result, so its existence isn't revealed.
EXPIRED = "This result has expired. Ask the question again."
BOM = "\ufeff"  # so Excel reads the CSV as UTF-8


@router.get("/{result_id}", response_model=None)
async def get_result(
    result_id: uuid.UUID,
    request: Request,
    user: SignedIn,
    format: Literal["json", "csv"] = "json",
) -> dict | Response:
    state = request.app.state
    async with state.session_factory() as session:
        owner = await session.scalar(
            select(QueryRun.user_id).where(QueryRun.result_id == result_id)
        )
    result = await state.results.get(str(result_id)) if owner == user.id else None
    return result_response(result, format)


def result_response(result: QueryResult | None, format: Literal["json", "csv"]) -> dict | Response:
    """The rows as JSON or as a CSV download. 404 for a result that is gone or isn't the reader's."""
    if result is None:
        raise HTTPException(404, EXPIRED)

    if format == "csv":
        filename = f"selectai-{result.result_id[:8]}.csv"
        return Response(
            BOM + to_csv(result),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    return {
        "result_id": result.result_id,
        "columns": [c.model_dump() for c in result.columns],
        "rows": result.rows,
        "truncated": result.truncated,
    }

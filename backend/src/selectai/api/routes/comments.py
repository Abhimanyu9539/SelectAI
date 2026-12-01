"""Comments on reports. Anyone who may view the dashboard reads and writes them, by the dashboard's own rule."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, StringConstraints
from sqlalchemy.ext.asyncio import AsyncSession

from selectai.api.dashboards import view_or_raise, view_report_or_raise
from selectai.api.deps import CurrentUser, SignedIn, get_session
from selectai.appdb.models import Dashboard, ReportComment
from selectai.dashboards.store import add_comment, delete_comment, get_comment, get_report, list_comments

router = APIRouter(tags=["comments"])

Session = Annotated[AsyncSession, Depends(get_session)]
Body = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
NOT_FOUND = "Comment not found."
CANT_DELETE = "Only the author or the dashboard owner can delete this comment."


class NewComment(BaseModel):
    body: Body


@router.get("/reports/{report_id}/comments")
async def list_all(report_id: uuid.UUID, user: SignedIn, session: Session) -> list[dict]:
    report, dashboard = await view_report_or_raise(session, user, report_id)
    return [_view(comment, name, user, dashboard) for comment, name in await list_comments(session, report.id)]


@router.post("/reports/{report_id}/comments", status_code=201)
async def add(report_id: uuid.UUID, body: NewComment, user: SignedIn, session: Session) -> dict:
    report, dashboard = await view_report_or_raise(session, user, report_id)
    comment = await add_comment(session, report.id, user.id, body.body)
    return _view(comment, user.name, user, dashboard)


@router.delete("/comments/{comment_id}", status_code=204)
async def delete(comment_id: uuid.UUID, user: SignedIn, session: Session) -> None:
    comment = await get_comment(session, comment_id)
    if comment is None:
        raise HTTPException(404, NOT_FOUND)
    report = await get_report(session, comment.report_id)
    dashboard = await view_or_raise(session, user, report.dashboard_id, NOT_FOUND)
    if not _can_delete(comment, user, dashboard):
        raise HTTPException(403, CANT_DELETE)
    await delete_comment(session, comment.id)


def _view(comment: ReportComment, user_name: str, viewer: CurrentUser, dashboard: Dashboard) -> dict:
    return {
        "id": comment.id,
        "user_name": user_name,
        "body": comment.body,
        "created_at": comment.created_at,
        "mine": comment.user_id == viewer.id,
        "can_delete": _can_delete(comment, viewer, dashboard),
    }


def _can_delete(comment: ReportComment, user: CurrentUser, dashboard: Dashboard) -> bool:
    return user.id in (comment.user_id, dashboard.owner_id)

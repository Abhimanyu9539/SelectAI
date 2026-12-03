"""Reports: put an answer or a saved query on a dashboard, then change, refresh or remove it.

Only the dashboard's owner changes its reports; anyone who may view the dashboard refreshes them. A report over the
scan limit waits for the owner or an admin to approve it, or for the owner to put a narrower answer in its place.
PUT /dashboards/{id}/layout arranges them.
"""

import uuid
from datetime import UTC, datetime
from typing import Annotated, Any, Literal, Self

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from selectai.agent.specs import ChartSpec, chart_problems
from selectai.api.dashboards import (
    report_view,
    require_fits,
    require_owner,
    start_refresh,
    view_or_raise,
    view_report_or_raise,
)
from selectai.api.deps import CurrentUser, SignedIn, get_session
from selectai.api.redact import redact_for
from selectai.api.routes.conversations import start_conversation
from selectai.api.routes.dashboards import MAX_NAME, Name
from selectai.api.routes.saved_queries import NOT_FOUND as NO_SAVED_QUERY
from selectai.api.saving import ShownQuery, save_shown_query, shown_query
from selectai.appdb.models import Dashboard, QueryRun, Report, SavedQuery
from selectai.appdb.saved_queries import get_saved_query
from selectai.dashboards.refresh import OwnerCantRun, claim_for_refresh, owner_context
from selectai.dashboards.store import (
    GridItem,
    comment_counts,
    create_report,
    default_size,
    delete_report,
    list_reports,
    next_slot,
    update_report,
)
from selectai.query.parse import QueryRejected
from selectai.query.runner import QueryFailed

router = APIRouter(tags=["reports"])

Session = Annotated[AsyncSession, Depends(get_session)]
RefreshMode = Literal["with_dashboard", "manual"]
REFRESHING = "This report is already refreshing."
CANT_APPROVE = "Only the dashboard owner or an admin can approve this report."
NOT_WAITING = "This report doesn't need approval."
NARROWER = "Only include the last 7 days."


class ReportIn(BaseModel):
    """What to pin: an answer (conversation_id and turn), or a saved query."""

    conversation_id: uuid.UUID | None = None
    turn: int | None = None
    saved_query_id: uuid.UUID | None = None
    name: Name | None = None
    refresh_mode: RefreshMode = "with_dashboard"

    @model_validator(mode="after")
    def _one_source(self) -> Self:
        given = [v is not None for v in (self.conversation_id, self.turn, self.saved_query_id)]
        if given not in ([True, True, False], [False, False, True]):
            raise ValueError("Give either conversation_id and turn, or saved_query_id.")
        return self


class ReportChange(BaseModel):
    """Only the fields sent are changed, so the defaults are never used. A null chart_spec shows the table only."""

    name: Name = ""
    chart_spec: ChartSpec | None = None
    refresh_mode: RefreshMode = "with_dashboard"


class AnswerRef(BaseModel):
    conversation_id: uuid.UUID
    turn: int


@router.post("/dashboards/{dashboard_id}/reports", status_code=201)
async def add_report(
    dashboard_id: uuid.UUID, body: ReportIn, request: Request, user: SignedIn, session: Session
) -> dict:
    """A pinned answer keeps its result. A saved query has none yet, so the report's first refresh starts here."""
    dashboard = await view_or_raise(session, user, dashboard_id)
    require_owner(user, dashboard)
    if body.saved_query_id is None:
        store = request.app.state.store
        shown = await _fitting_answer(store, session, user, dashboard, body.conversation_id, body.turn)
        saved, result = await _save_answer(session, user, shown)
    else:
        saved, result = await _from_saved_query(session, user, dashboard, body.saved_query_id)

    w, h = default_size(ChartSpec.model_validate(saved.chart_spec) if saved.chart_spec else None)
    x, y = next_slot([GridItem(**r.grid) for r in await list_reports(session, dashboard.id)], w, h)
    report = await create_report(
        session,
        dashboard.id,
        saved.id,
        body.name or _default_name(saved),
        saved.chart_spec,
        {"x": x, "y": y, "w": w, "h": h},
        body.refresh_mode,
        **result,
    )
    view = report_view(report, saved, comment_count=0)
    if report.status == "new":
        await start_refresh(request.app.state, session, [report.id])
    return redact_for(user.role, view)


@router.patch("/reports/{report_id}")
async def change(report_id: uuid.UUID, body: ReportChange, request: Request, user: SignedIn, session: Session) -> dict:
    report, dashboard = await view_report_or_raise(session, user, report_id)
    require_owner(user, dashboard)
    if body.chart_spec is not None and report.last_result_id is not None:
        # Without a result, or once it has expired, there is nothing to check the chart against.
        result = await request.app.state.results.get(str(report.last_result_id))
        problems = chart_problems(body.chart_spec, [c.name for c in result.columns]) if result else []
        if problems:
            raise HTTPException(422, " ".join(problems))
    report = await update_report(session, report.id, **body.model_dump(mode="json", exclude_unset=True))
    saved = await get_saved_query(session, report.saved_query_id)
    comments = await comment_counts(session, dashboard.id)
    return redact_for(user.role, report_view(report, saved, comments.get(report.id, 0)))


@router.post("/reports/{report_id}/refresh", status_code=202)
async def refresh(report_id: uuid.UUID, request: Request, user: SignedIn, session: Session) -> dict:
    report, _ = await view_report_or_raise(session, user, report_id)
    return await _refresh_one(request.app.state, session, report)


@router.post("/reports/{report_id}/approve", status_code=202)
async def approve(report_id: uuid.UUID, request: Request, user: SignedIn, session: Session) -> dict:
    """Let this SQL go over the owner's scan limit from now on, and refresh. Changed SQL needs a new approval."""
    state = request.app.state
    report, dashboard = await view_report_or_raise(session, user, report_id)
    if dashboard.owner_id != user.id and user.role != "admin":
        raise HTTPException(403, CANT_APPROVE)
    if report.status != "needs_approval":
        raise HTTPException(409, NOT_WAITING)
    saved = await get_saved_query(session, report.saved_query_id)
    try:
        # The owner's context, whoever approves: a refresh runs as the owner and looks for the owner's approval.
        ctx = await owner_context(session, dashboard, report)
        await state.query_service.record_approval(ctx, saved.sql, approved_by=user.id)
    except OwnerCantRun as e:
        raise HTTPException(409, str(e)) from None
    except (QueryRejected, QueryFailed) as e:
        raise HTTPException(422, str(e)) from None
    return await _refresh_one(state, session, report)


@router.post("/reports/{report_id}/narrow", status_code=201)
async def narrow(report_id: uuid.UUID, request: Request, user: SignedIn, session: Session) -> dict:
    """Ask the report's question again for the last 7 days only. PUT /reports/{id}/source then takes the answer."""
    report, dashboard = await view_report_or_raise(session, user, report_id)
    require_owner(user, dashboard)
    saved = await get_saved_query(session, report.saved_query_id)
    question = f"{saved.question.strip()} {NARROWER}"
    return {"conversation_id": await start_conversation(request.app.state, user, dashboard.connection_id, question)}


@router.put("/reports/{report_id}/source")
async def replace_source(
    report_id: uuid.UUID, body: AnswerRef, request: Request, user: SignedIn, session: Session
) -> dict:
    """Show this answer in the report instead. It becomes a new saved query, and the old one stays.

    A name nobody changed follows the new answer: "Scrap, last 30 days" would be wrong over 7 days of data.
    """
    state = request.app.state
    report, dashboard = await view_report_or_raise(session, user, report_id)
    require_owner(user, dashboard)
    shown = await _fitting_answer(state.store, session, user, dashboard, body.conversation_id, body.turn)
    # Claimed like for a refresh: one that is still running would put the old query's result back when it ends.
    if not await claim_for_refresh(session, [report.id], datetime.now(UTC), state.settings.refresh_stale_after_s):
        raise HTTPException(409, REFRESHING)
    unnamed = report.name == _default_name(await get_saved_query(session, report.saved_query_id))
    saved, result = await _save_answer(session, user, shown)
    report = await update_report(
        session,
        report.id,
        name=_default_name(saved) if unnamed else report.name,
        saved_query_id=saved.id,
        chart_spec=saved.chart_spec,
        status_detail=None,
        insight=None,
        refresh_started_at=None,
        **result,
    )
    comments = await comment_counts(session, dashboard.id)
    return redact_for(user.role, report_view(report, saved, comments.get(report.id, 0)))


@router.delete("/reports/{report_id}", status_code=204)
async def delete(report_id: uuid.UUID, user: SignedIn, session: Session) -> None:
    report, dashboard = await view_report_or_raise(session, user, report_id)
    require_owner(user, dashboard)
    await delete_report(session, report.id)


async def _refresh_one(app_state, session: AsyncSession, report: Report) -> dict[str, list[uuid.UUID]]:
    queued = await start_refresh(app_state, session, [report.id])
    if not queued:
        raise HTTPException(409, REFRESHING)
    return {"queued": queued}


async def _fitting_answer(
    store, session: AsyncSession, user: CurrentUser, dashboard: Dashboard, conversation_id: uuid.UUID, turn: int
) -> ShownQuery:
    """What the answer shows, if it may go on the dashboard. Nothing is saved yet, so a refusal leaves nothing behind."""
    shown = await shown_query(store, user, conversation_id, turn)
    await require_fits(session, user, dashboard, shown.connection_id, shown.sql)
    return shown


async def _save_answer(
    session: AsyncSession, user: CurrentUser, shown: ShownQuery
) -> tuple[SavedQuery, dict[str, Any]]:
    """A new saved query from the answer, and the report fields for the result it shows."""
    saved = await save_shown_query(session, user, shown)
    run = (await session.scalars(select(QueryRun).where(QueryRun.result_id == shown.result_id))).one()
    result = {
        "status": "ok",
        "last_run_id": run.id,
        "last_result_id": run.result_id,
        "last_refreshed_at": run.created_at,
    }
    return saved, result


async def _from_saved_query(
    session: AsyncSession, user: CurrentUser, dashboard: Dashboard, saved_query_id: uuid.UUID
) -> tuple[SavedQuery, dict[str, Any]]:
    saved = await get_saved_query(session, saved_query_id)
    if saved is None or saved.owner_id != user.id:
        raise HTTPException(404, NO_SAVED_QUERY)
    await require_fits(session, user, dashboard, saved.connection_id, saved.sql)
    return saved, {"status": "new"}


def _default_name(saved: SavedQuery) -> str:
    title = saved.chart_spec["title"].strip() if saved.chart_spec else ""
    return (title or saved.question)[:MAX_NAME]

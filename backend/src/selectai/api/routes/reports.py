"""Reports: put an answer or a saved query on a dashboard, then change, refresh or remove it.

Only the dashboard's owner changes its reports; anyone who may view the dashboard refreshes them.
PUT /dashboards/{id}/layout arranges them.
"""

import uuid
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
from selectai.api.routes.dashboards import MAX_NAME, Name
from selectai.api.routes.saved_queries import NOT_FOUND as NO_SAVED_QUERY
from selectai.api.saving import save_shown_query, shown_query
from selectai.appdb.models import Dashboard, QueryRun, SavedQuery
from selectai.appdb.saved_queries import get_saved_query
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

router = APIRouter(tags=["reports"])

Session = Annotated[AsyncSession, Depends(get_session)]
RefreshMode = Literal["with_dashboard", "manual"]
REFRESHING = "This report is already refreshing."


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


@router.post("/dashboards/{dashboard_id}/reports", status_code=201)
async def add_report(
    dashboard_id: uuid.UUID, body: ReportIn, request: Request, user: SignedIn, session: Session
) -> dict:
    """A pinned answer keeps its result. A saved query has none yet, so the report's first refresh starts here."""
    dashboard = await view_or_raise(session, user, dashboard_id)
    require_owner(user, dashboard)
    if body.saved_query_id is None:
        saved, result = await _from_answer(request.app.state.store, session, user, dashboard, body)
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
    queued = await start_refresh(request.app.state, session, [report.id])
    if not queued:
        raise HTTPException(409, REFRESHING)
    return {"queued": queued}


@router.delete("/reports/{report_id}", status_code=204)
async def delete(report_id: uuid.UUID, user: SignedIn, session: Session) -> None:
    report, dashboard = await view_report_or_raise(session, user, report_id)
    require_owner(user, dashboard)
    await delete_report(session, report.id)


async def _from_answer(
    store, session: AsyncSession, user: CurrentUser, dashboard: Dashboard, body: ReportIn
) -> tuple[SavedQuery, dict[str, Any]]:
    """A new saved query from the answer, and the report fields for the result it shows."""
    shown = await shown_query(store, user, body.conversation_id, body.turn)
    # Before saving, so a refused answer leaves no saved query behind.
    await require_fits(session, user, dashboard, shown.connection_id, shown.sql)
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

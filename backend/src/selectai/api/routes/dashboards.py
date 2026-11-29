"""Dashboards: make, list, view, change and delete them, and read their reports' results.

Only the owner changes a dashboard. The people on its share list view it, and staff never get a report's SQL.
"""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, StringConstraints
from sqlalchemy.ext.asyncio import AsyncSession

from selectai.api.dashboards import (
    dashboard_summary,
    dashboard_view,
    find_dashboard,
    require_owner,
    view_or_raise,
)
from selectai.api.deps import SignedIn, get_session
from selectai.api.redact import redact_for
from selectai.api.routes.results import result_response
from selectai.api.runs import direct_run_context
from selectai.dashboards.access import can_see_data
from selectai.dashboards.store import (
    create_dashboard,
    delete_dashboard,
    list_dashboards_for,
    list_reports,
    update_dashboard,
)

router = APIRouter(prefix="/dashboards", tags=["dashboards"])

Session = Annotated[AsyncSession, Depends(get_session)]
MAX_NAME = 80
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_NAME)]
Folder = Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)]


class NewDashboard(BaseModel):
    name: Name
    folder: Folder = ""
    connection_id: str


class DashboardChange(BaseModel):
    """Only the fields sent are changed, so the defaults are never used."""

    name: Name = ""
    folder: Folder = ""
    insights_on: bool = True


@router.post("", status_code=201)
async def create(body: NewDashboard, request: Request, user: SignedIn, session: Session) -> dict:
    await direct_run_context(request.app.state, user, body.connection_id)  # refuses a database they can't use
    dashboard = await create_dashboard(session, user.id, body.name, body.folder, body.connection_id)
    return redact_for(user.role, await dashboard_view(session, user, dashboard))


@router.get("")
async def list_visible(user: SignedIn, session: Session) -> list[dict]:
    """The user's own dashboards, and the shared ones whose data they may see. None of it is report data."""
    return [
        await dashboard_summary(session, user, d)
        for d in await list_dashboards_for(session, user.id)
        if d.owner_id == user.id or await can_see_data(session, user.id, user.role, d)
    ]


@router.get("/{dashboard_id}")
async def get_one(dashboard_id: uuid.UUID, user: SignedIn, session: Session) -> dict:
    dashboard = await view_or_raise(session, user, dashboard_id)
    return redact_for(user.role, await dashboard_view(session, user, dashboard))


@router.patch("/{dashboard_id}")
async def change(dashboard_id: uuid.UUID, body: DashboardChange, user: SignedIn, session: Session) -> dict:
    dashboard = await view_or_raise(session, user, dashboard_id)  # the reply holds the reports
    require_owner(user, dashboard)
    dashboard = await update_dashboard(session, dashboard.id, **body.model_dump(exclude_unset=True))
    return redact_for(user.role, await dashboard_view(session, user, dashboard))


@router.delete("/{dashboard_id}", status_code=204)
async def delete(dashboard_id: uuid.UUID, user: SignedIn, session: Session) -> None:
    """An owner who may no longer see the data can still delete the dashboard."""
    dashboard = await find_dashboard(session, user, dashboard_id)
    require_owner(user, dashboard)
    await delete_dashboard(session, dashboard.id)


@router.get("/{dashboard_id}/results/{result_id}", response_model=None)
async def get_result(
    dashboard_id: uuid.UUID,
    result_id: uuid.UUID,
    request: Request,
    user: SignedIn,
    session: Session,
    format: Literal["json", "csv"] = "json",
) -> dict | Response:
    """Like GET /results/{result_id}, for the results its reports show now only."""
    dashboard = await view_or_raise(session, user, dashboard_id)
    on_show = result_id in {r.last_result_id for r in await list_reports(session, dashboard.id)}
    result = await request.app.state.results.get(str(result_id)) if on_show else None
    return result_response(result, format)

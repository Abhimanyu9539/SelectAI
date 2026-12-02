"""Dashboards: make, list, view, change, arrange, share, refresh and delete them, and read their reports' results.

Only the owner changes a dashboard. The people on its share list view and refresh it, and staff never get a report's
SQL.
"""

import uuid
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, StringConstraints
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from selectai.api.dashboards import (
    dashboard_summary,
    dashboard_view,
    find_dashboard,
    require_owner,
    start_refresh,
    view_or_raise,
)
from selectai.api.deps import SignedIn, get_session
from selectai.api.redact import redact_for
from selectai.api.routes.results import result_response
from selectai.api.runs import direct_run_context
from selectai.appdb.models import Dashboard, User
from selectai.connections.registry import get_connection
from selectai.dashboards.access import can_see_data, dashboard_tables, first_hidden_table
from selectai.dashboards.schedule import next_run, validate_schedule
from selectai.dashboards.store import (
    GridItem,
    create_dashboard,
    delete_dashboard,
    fits_grid,
    list_dashboards_for,
    list_reports,
    set_layout,
    set_shares,
    shared_users,
    update_dashboard,
)

router = APIRouter(prefix="/dashboards", tags=["dashboards"])

Session = Annotated[AsyncSession, Depends(get_session)]
MAX_NAME = 80
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_NAME)]
Folder = Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)]
INCOMPLETE_LAYOUT = "The layout must list every report once."
OFF_GRID = "The layout doesn't fit the 12-column grid."
NO_USER = "User not found."


class NewDashboard(BaseModel):
    name: Name
    folder: Folder = ""
    connection_id: str
    insights_on: bool = True
    schedule: str | None = None


class DashboardChange(BaseModel):
    """Only the fields sent are changed, so the defaults are never used. A null schedule turns it off."""

    name: Name = ""
    folder: Folder = ""
    insights_on: bool = True
    schedule: str | None = None


class LayoutItem(BaseModel):
    report_id: uuid.UUID
    x: int
    y: int
    w: int
    h: int


class ShareList(BaseModel):
    user_ids: list[uuid.UUID]


@router.post("", status_code=201)
async def create(body: NewDashboard, request: Request, user: SignedIn, session: Session) -> dict:
    await direct_run_context(request.app.state, user, body.connection_id)  # refuses a database they can't use
    schedule = _schedule_fields(body.schedule, request.app.state.settings.app_timezone)
    dashboard = await create_dashboard(
        session, user.id, body.name, body.folder, body.connection_id, insights_on=body.insights_on, **schedule
    )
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
async def change(
    dashboard_id: uuid.UUID, body: DashboardChange, request: Request, user: SignedIn, session: Session
) -> dict:
    dashboard = await view_or_raise(session, user, dashboard_id)  # the reply holds the reports
    require_owner(user, dashboard)
    fields = body.model_dump(exclude_unset=True)
    if "schedule" in fields:
        fields |= _schedule_fields(body.schedule, request.app.state.settings.app_timezone)
    dashboard = await update_dashboard(session, dashboard.id, **fields)
    return redact_for(user.role, await dashboard_view(session, user, dashboard))


@router.put("/{dashboard_id}/layout")
async def arrange(
    dashboard_id: uuid.UUID, layout: list[LayoutItem], user: SignedIn, session: Session
) -> list[LayoutItem]:
    dashboard = await view_or_raise(session, user, dashboard_id)
    require_owner(user, dashboard)
    report_ids = {r.id for r in await list_reports(session, dashboard.id)}
    grids = {i.report_id: GridItem(i.x, i.y, i.w, i.h) for i in layout}
    if len(layout) != len(report_ids) or grids.keys() != report_ids:
        raise HTTPException(422, INCOMPLETE_LAYOUT)
    if not all(fits_grid(grid) for grid in grids.values()):
        raise HTTPException(422, OFF_GRID)
    await set_layout(session, dashboard.id, grids)
    return layout


@router.get("/{dashboard_id}/shares")
async def get_shares(dashboard_id: uuid.UUID, user: SignedIn, session: Session) -> list[dict]:
    dashboard = await view_or_raise(session, user, dashboard_id)
    require_owner(user, dashboard)
    return await _share_list(session, dashboard)


@router.put("/{dashboard_id}/shares")
async def share(dashboard_id: uuid.UUID, body: ShareList, user: SignedIn, session: Session) -> list[dict]:
    """Replace the share list. Everyone on it must be able to see all the data, or nothing changes."""
    dashboard = await view_or_raise(session, user, dashboard_id)
    require_owner(user, dashboard)
    user_ids = set(body.user_ids) - {dashboard.owner_id}
    people = list(await session.scalars(select(User).where(User.id.in_(user_ids)).order_by(User.name)))
    if len(people) != len(user_ids):
        raise HTTPException(422, NO_USER)
    for person in people:
        await _require_can_view(session, person, dashboard)
    await set_shares(session, dashboard.id, [p.id for p in people])
    return await _share_list(session, dashboard)


@router.post("/{dashboard_id}/refresh", status_code=202)
async def refresh_all(dashboard_id: uuid.UUID, request: Request, user: SignedIn, session: Session) -> dict:
    """Every report, the manual ones included, except those that are refreshing already."""
    dashboard = await view_or_raise(session, user, dashboard_id)
    reports = await list_reports(session, dashboard.id)
    return {"queued": await start_refresh(request.app.state, session, [r.id for r in reports])}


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


async def _share_list(session: AsyncSession, dashboard: Dashboard) -> list[dict]:
    return [{"user_id": u.id, "name": u.name, "email": u.email} for u in await shared_users(session, dashboard.id)]


async def _require_can_view(session: AsyncSession, person: User, dashboard: Dashboard) -> None:
    """422 for an account that's off, or that may not see the database or one of the tables the reports use."""
    if not person.is_active:
        raise HTTPException(422, f"{person.name}'s account is turned off.")
    if await can_see_data(session, person.id, person.role, dashboard):
        return
    connection = await get_connection(session, dashboard.connection_id)
    tables = await dashboard_tables(session, dashboard.id)
    # Without reports there's no table to name, so it's the database they can't see.
    hidden = await first_hidden_table(session, person.id, person.role, connection.id, tables) or connection.name
    raise HTTPException(422, f"{person.name} can't see {hidden}, so you can't share this dashboard with them.")


def _schedule_fields(schedule: str | None, tz: str) -> dict[str, Any]:
    """What to store for this schedule, or for none. 422 if it can't be used."""
    if schedule is None:
        return {"schedule": None, "next_refresh_at": None}
    try:
        validate_schedule(schedule)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    return {"schedule": schedule, "next_refresh_at": next_run(schedule, datetime.now(UTC), tz)}

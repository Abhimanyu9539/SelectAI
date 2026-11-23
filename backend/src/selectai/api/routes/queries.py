"""Anyone polls their own run in the background."""

import uuid

from fastapi import APIRouter, HTTPException, Request

from selectai.api.deps import SignedIn
from selectai.api.runs import RunView, stored_run_view
from selectai.appdb.models import QueryRun

router = APIRouter(tags=["queries"])

NO_RUN = "Query run not found."


@router.get("/query-runs/{run_id}")
async def get_run(run_id: uuid.UUID, request: Request, user: SignedIn) -> RunView:
    """How the user's run is doing. 404 also for another user's run, so its existence isn't revealed."""
    state = request.app.state
    # Pending first: the row can already say ok while the run's last step (on_done) is still being saved.
    if state.pending_runs.get(run_id) == user.id:
        return RunView(status="running")
    async with state.session_factory() as session:
        run = await session.get(QueryRun, run_id)
    if run is None or run.user_id != user.id:
        raise HTTPException(404, NO_RUN)
    return stored_run_view(run)

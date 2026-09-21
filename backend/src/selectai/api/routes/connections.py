"""The databases the user's role can ask about, with a few example questions for each."""

from functools import lru_cache

import yaml
from fastapi import APIRouter, Request
from sqlalchemy import select

from selectai.api.deps import SignedIn
from selectai.appdb.models import Connection, SchemaTable
from selectai.connections.registry import UnknownConnection, get_policy
from selectai.synth.descriptions import SCHEMA_DIR

router = APIRouter(prefix="/connections", tags=["connections"])

SUGGESTIONS_PATH = SCHEMA_DIR / "suggestions.yaml"


@lru_cache
def load_suggestions() -> dict[str, list[str]]:
    """Connection id -> example questions shown on the empty Ask page."""
    return yaml.safe_load(SUGGESTIONS_PATH.read_text(encoding="utf-8"))


@router.get("")
async def list_connections(request: Request, user: SignedIn) -> list[dict]:
    """Only connections the role has a policy for; table_count counts the tables it may see."""
    suggestions = load_suggestions()
    out = []
    async with request.app.state.session_factory() as session:
        connections = (
            await session.scalars(select(Connection).order_by(Connection.id))
        ).all()
        for c in connections:
            try:
                policy = await get_policy(session, user.role, c.id)
            except UnknownConnection:
                continue
            tables = await session.scalars(
                select(SchemaTable.name).where(SchemaTable.connection_id == c.id)
            )
            visible = [
                t
                for t in tables
                if policy.allowed_tables is None or t in policy.allowed_tables
            ]
            out.append(
                {
                    "id": c.id,
                    "name": c.name,
                    "engine": c.engine,
                    "status": c.status,
                    "table_count": len(visible),
                    "suggestions": suggestions.get(c.id, []),
                }
            )
    return out

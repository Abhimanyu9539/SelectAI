"""Result store: Redis for 4 hours, the query_runs audit row for 30 days."""

import uuid

import redis.asyncio as aioredis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from selectai.appdb.models import QueryRun
from selectai.query.results import QueryResult


class ResultStore:
    def __init__(self, redis: aioredis.Redis, session_factory: async_sessionmaker[AsyncSession], ttl_s: int):
        self.redis = redis
        self.session_factory = session_factory
        self.ttl_s = ttl_s

    async def put(self, r: QueryResult) -> None:
        await self.redis.setex(f"result:{r.result_id}", self.ttl_s, r.model_dump_json())

    async def get(self, result_id: str) -> QueryResult | None:
        """Redis first; on a miss, the query_runs row (which then goes back into Redis)."""
        cached = await self.redis.get(f"result:{result_id}")
        if cached is not None:
            return QueryResult.model_validate_json(cached)
        try:
            run_result_id = uuid.UUID(result_id)
        except ValueError:
            return None
        async with self.session_factory() as session:
            run = await session.scalar(select(QueryRun).where(QueryRun.result_id == run_result_id))
        if run is None or run.result_rows is None:
            return None
        r = QueryResult(
            result_id=result_id, columns=run.result_columns, rows=run.result_rows,
            truncated=run.truncated, duration_s=run.duration_s or 0.0,
        )
        await self.put(r)
        return r

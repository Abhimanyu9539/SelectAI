"""QueryService: every statement, whoever wrote it, goes through the same checks before it runs.

Checks in order: parse check, table allow-list, row cap, scan estimate (with approval), timeout.
The read-only login behind the URL is the first check. Each call writes exactly one query_runs row.
"""

import asyncio
import uuid
from dataclasses import dataclass
from typing import Literal

from opentelemetry import trace
from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from selectai.appdb.models import Approval, Connection, QueryRun, Report, SavedQuery
from selectai.catalog.catalog import Catalog
from selectai.config import Settings
from selectai.connections.registry import AccessPolicy, ConnectionInfo, get_target_url
from selectai.observability.tracing import set_attributes, traced
from selectai.query.access import check_access
from selectai.query.dispatch import ApprovedQueryDispatcher, run_query
from selectai.query.estimate import estimate_rows_scanned, estimate_seconds
from selectai.query.fingerprint import approval_hash, normalize_sql
from selectai.query.parse import QueryRejected, validate_select
from selectai.query.results import QueryResult
from selectai.query.rowcap import apply_row_cap
from selectai.query.runner import QueryFailed, QueryTimeout, get_engine, query_error
from selectai.query.store import ResultStore

# Written in SQL as '{today}'. Each run fills in today's date, so a saved query's period moves forward every day.
TODAY = "{today}"


@dataclass(frozen=True)
class QueryContext:
    user_id: uuid.UUID
    role: Literal["admin", "staff"]
    connection: ConnectionInfo
    catalog: Catalog  # already filtered by the policy
    policy: AccessPolicy
    conversation_id: uuid.UUID | None
    saved_query_id: uuid.UUID | None = None  # set when a saved query is rerun
    report_id: uuid.UUID | None = None  # set when a dashboard report is refreshed


class CheckOutcome(BaseModel):
    status: Literal["ok", "rejected", "needs_approval"]
    reason: str | None
    final_sql: str | None  # with the row cap applied
    sql_hash: str | None
    rows_scanned_estimate: int | None
    estimated_seconds: float | None
    scan_limit: int
    tables: list[str]
    approved: bool  # True when an approval for this hash exists
    run_id: uuid.UUID


class RunOutcome(BaseModel):
    status: Literal["ok", "rejected", "needs_approval", "timeout", "error"]
    reason: str | None
    final_sql: str | None
    rows_scanned_estimate: int | None
    result: QueryResult | None
    run_id: uuid.UUID
    # Filled once the query got through preparation; an approval prompt shows them.
    tables: list[str] = []
    estimated_seconds: float | None = None
    scan_limit: int | None = None


@dataclass
class _Prepared:
    final_sql: str
    sql_hash: str
    tables: list[str]
    estimate: int
    over_limit: bool
    approval_id: uuid.UUID | None  # looked up only when over the limit

    @property
    def needs_approval(self) -> bool:
        return self.over_limit and self.approval_id is None


class QueryService:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        store: ResultStore,
        settings: Settings,
        dispatcher: ApprovedQueryDispatcher,
    ):
        self.session_factory = session_factory
        self.store = store
        self.settings = settings
        self.dispatcher = dispatcher

    async def check(self, ctx: QueryContext, sql: str) -> CheckOutcome:
        try:
            prep = await self._prepare(ctx, sql)
        except (QueryRejected, QueryFailed) as e:
            reason = _reason(e)
            run_id = await self._insert_run(
                ctx, sql, None, status="rejected", error=reason
            )
            return CheckOutcome(
                status="rejected",
                reason=reason,
                final_sql=None,
                sql_hash=None,
                rows_scanned_estimate=None,
                estimated_seconds=None,
                scan_limit=ctx.policy.scan_limit,
                tables=[],
                approved=False,
                run_id=run_id,
            )

        status = "needs_approval" if prep.needs_approval else "ok"
        reason = (
            _over_limit_reason(prep.estimate, ctx.policy.scan_limit)
            if prep.needs_approval
            else None
        )
        run_id = await self._insert_run(ctx, sql, prep, status=status, error=reason)
        return CheckOutcome(
            status=status,
            reason=reason,
            final_sql=prep.final_sql,
            sql_hash=prep.sql_hash,
            rows_scanned_estimate=prep.estimate,
            estimated_seconds=self._estimated_seconds(ctx, prep.estimate),
            scan_limit=ctx.policy.scan_limit,
            tables=prep.tables,
            approved=prep.approval_id is not None,
            run_id=run_id,
        )

    async def run(
        self,
        ctx: QueryContext,
        sql: str,
        *,
        run_id: uuid.UUID | None = None,
        always_ask: bool = False,
    ) -> RunOutcome:
        """Prepares the query again; never trusts an earlier check. Traced as query.run, without the SQL.

        The query_runs row gets `run_id` when given, so a caller can hand out the id before the run ends.
        With `always_ask`, a query over the scan limit gives needs_approval even if it was approved before.
        """
        with traced("query.run", connection_id=ctx.connection.id) as span:
            outcome = await self._run(ctx, sql, run_id, always_ask)
            set_attributes(
                span,
                status=outcome.status,
                rows_scanned_estimate=outcome.rows_scanned_estimate,
                rows_returned=len(outcome.result.rows) if outcome.result else None,
                duration_s=outcome.result.duration_s if outcome.result else None,
            )
            return outcome

    async def _run(
        self, ctx: QueryContext, sql: str, run_id: uuid.UUID | None, always_ask: bool
    ) -> RunOutcome:
        try:
            prep = await self._prepare(ctx, sql)
        except (QueryRejected, QueryFailed) as e:
            reason = _reason(e)
            run_id = await self._insert_run(
                ctx, sql, None, run_id, status="rejected", error=reason
            )
            return RunOutcome(
                status="rejected",
                reason=reason,
                final_sql=None,
                rows_scanned_estimate=None,
                result=None,
                run_id=run_id,
            )

        trace.get_current_span().set_attribute("sql_hash", prep.sql_hash)
        prepared = {
            "final_sql": prep.final_sql,
            "rows_scanned_estimate": prep.estimate,
            "tables": prep.tables,
            "estimated_seconds": self._estimated_seconds(ctx, prep.estimate),
            "scan_limit": ctx.policy.scan_limit,
        }
        if prep.needs_approval or (always_ask and prep.over_limit):
            reason = _over_limit_reason(prep.estimate, ctx.policy.scan_limit)
            run_id = await self._insert_run(
                ctx, sql, prep, run_id, status="needs_approval", error=reason
            )
            return RunOutcome(
                status="needs_approval",
                reason=reason,
                result=None,
                run_id=run_id,
                **prepared,
            )

        approved = prep.approval_id is not None
        queued_id = (
            await self._insert_run(ctx, sql, prep, run_id, status="queued")
            if approved
            else None
        )
        timeout_s = (
            self.settings.approved_timeout_s
            if approved
            else self.settings.normal_timeout_s
        )
        result, reason = None, None
        try:
            if approved:
                result = await self.dispatcher.run_approved(
                    ctx.connection.id, prep.final_sql
                )
            else:
                result = await run_query(
                    self.session_factory,
                    self.settings,
                    ctx.connection.id,
                    prep.final_sql,
                    timeout_s,
                )
            status = "ok"
        except QueryTimeout:
            status, reason = (
                "timeout",
                f"The query ran longer than {timeout_s} seconds and was stopped. Try a narrower query.",
            )
        except QueryFailed as e:
            status, reason = "error", str(e)

        fields = {"status": status, "error": reason}
        if result is not None:
            await self.store.put(result)
            fields |= {
                "result_id": uuid.UUID(result.result_id),
                "result_columns": [c.model_dump() for c in result.columns],
                "result_rows": result.rows,
                "rows_returned": len(result.rows),
                "truncated": result.truncated,
                "duration_s": result.duration_s,
            }
        if queued_id is None:
            run_id = await self._insert_run(ctx, sql, prep, run_id, **fields)
        else:
            run_id = queued_id
            async with self.session_factory() as session:
                await session.execute(
                    update(QueryRun).where(QueryRun.id == run_id).values(**fields)
                )
                await session.commit()
        if result is not None:
            await self._learn_speed(ctx.connection.id, prep.estimate, result.duration_s)
        return RunOutcome(
            status=status, reason=reason, result=result, run_id=run_id, **prepared
        )

    async def record_approval(
        self, ctx: QueryContext, sql: str, approved_by: uuid.UUID
    ) -> uuid.UUID:
        """Raises QueryRejected or QueryFailed if the SQL doesn't pass the checks."""
        prep = await self._prepare(ctx, sql)
        approval = Approval(
            id=uuid.uuid4(),
            sql_hash=prep.sql_hash,
            user_id=ctx.user_id,
            connection_id=ctx.connection.id,
            approved_by=approved_by,
        )
        async with self.session_factory() as session:
            session.add(approval)
            await session.commit()
        return approval.id

    async def _prepare(self, ctx: QueryContext, sql: str) -> _Prepared:
        """Parse check, allow-list, row cap, hash and scan estimate. Raises QueryRejected or QueryFailed."""
        parsed = validate_select(sql, ctx.connection.dialect)
        check_access(parsed, ctx.catalog, ctx.policy)
        today = self.settings.today.isoformat()
        final_sql = apply_row_cap(parsed, self.settings.row_cap + 1).replace(TODAY, today)
        # Of the SQL as written, before the date goes in, so an approval still holds on the next day.
        sql_hash = approval_hash(ctx.connection.id, ctx.user_id, normalize_sql(parsed))

        async with self.session_factory() as session:
            url = await get_target_url(
                session, ctx.connection.id, self.settings.fernet_key.get_secret_value()
            )
        # The uncapped SQL: a LIMIT makes the plan look cheaper than the full scan.
        estimate = await asyncio.to_thread(
            _estimate,
            url,
            parsed.expression.sql(dialect=parsed.dialect).replace(TODAY, today),
            self.settings.normal_timeout_s,
        )

        over_limit = estimate > ctx.policy.scan_limit
        approval_id = None
        if over_limit:
            async with self.session_factory() as session:
                approval_id = await session.scalar(
                    select(Approval.id)
                    .where(Approval.sql_hash == sql_hash)
                    .order_by(Approval.created_at.desc())
                    .limit(1)
                )
        return _Prepared(
            final_sql,
            sql_hash,
            sorted(parsed.tables),
            estimate,
            over_limit,
            approval_id,
        )

    async def _insert_run(
        self,
        ctx: QueryContext,
        sql: str,
        prep: _Prepared | None,
        run_id: uuid.UUID | None = None,
        **fields,
    ) -> uuid.UUID:
        row = QueryRun(
            id=run_id or uuid.uuid4(),
            conversation_id=ctx.conversation_id,
            user_id=ctx.user_id,
            connection_id=ctx.connection.id,
            sql=sql,
            final_sql=prep.final_sql if prep else None,
            # A query that never parsed has no normalized form; the audit row hashes its text instead.
            sql_hash=prep.sql_hash
            if prep
            else approval_hash(ctx.connection.id, ctx.user_id, sql),
            rows_scanned_estimate=prep.estimate if prep else None,
            approval_id=prep.approval_id if prep else None,
            # A rejected query never got through preparation, so it read no tables.
            tables=prep.tables if prep else [],
            # Either can be deleted while the query runs. The run is kept without it, as for one deleted later.
            saved_query_id=_id_if_exists(SavedQuery, ctx.saved_query_id),
            report_id=_id_if_exists(Report, ctx.report_id),
            **fields,
        )
        async with self.session_factory() as session:
            session.add(row)
            await session.commit()
        return row.id

    def _estimated_seconds(self, ctx: QueryContext, estimate: int) -> float:
        rows_per_second = (
            ctx.connection.rows_per_second or self.settings.default_rows_per_second
        )
        return estimate_seconds(estimate, rows_per_second)

    async def _learn_speed(
        self, connection_id: str, estimate: int, duration_s: float
    ) -> None:
        """rows_per_second = 0.8 x old + 0.2 x observed, after a run big and slow enough to measure."""
        if estimate < 100_000 or duration_s < 0.5:
            return
        old = func.coalesce(
            Connection.rows_per_second, self.settings.default_rows_per_second
        )
        async with self.session_factory() as session:
            await session.execute(
                update(Connection)
                .where(Connection.id == connection_id)
                .values(rows_per_second=0.8 * old + 0.2 * (estimate / duration_s))
            )
            await session.commit()


def _id_if_exists(model: type[SavedQuery | Report], id: uuid.UUID | None):
    """For an INSERT: the id, or NULL when the row is gone by then."""
    return None if id is None else select(model.id).where(model.id == id).scalar_subquery()


def _estimate(url: str, sql: str, timeout_s: int) -> int:
    try:
        with get_engine(url).connect() as conn:
            return estimate_rows_scanned(conn, sql)
    except DBAPIError as e:
        raise query_error(e, timeout_s) from None


def _reason(e: QueryRejected | QueryFailed) -> str:
    return e.message if isinstance(e, QueryRejected) else str(e)


def _over_limit_reason(estimate: int, scan_limit: int) -> str:
    return (
        f"This query would scan about {estimate:,} rows, over the scan limit of {scan_limit:,}. "
        "Ask the user with request_go_ahead."
    )

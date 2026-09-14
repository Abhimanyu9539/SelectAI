"""Stand-ins for the services the agent calls, so agent tests need no database."""

import uuid

from selectai.query.results import QueryResult
from selectai.query.service import CheckOutcome, QueryContext, RunOutcome


class FakeQueryService:
    """Answers check and run from scripted outcomes keyed by SQL; any other SQL gets an `ok` outcome.

    `calls` records every ("check" | "run", sql) in order; `approvals` records every (sql, approved_by).
    """

    def __init__(self, check_outcomes: dict[str, CheckOutcome] | None = None,
                 run_outcomes: dict[str, RunOutcome] | None = None):
        self.check_outcomes = check_outcomes or {}
        self.run_outcomes = run_outcomes or {}
        self.calls: list[tuple[str, str]] = []
        self.approvals: list[tuple[str, uuid.UUID]] = []

    async def check(self, ctx: QueryContext, sql: str) -> CheckOutcome:
        self.calls.append(("check", sql))
        if sql in self.check_outcomes:
            return self.check_outcomes[sql]
        return CheckOutcome(status="ok", reason=None, final_sql=sql, sql_hash="fake-hash", rows_scanned_estimate=100,
                            estimated_seconds=0.1, scan_limit=ctx.policy.scan_limit, tables=[], approved=False,
                            run_id=uuid.uuid4())

    async def run(self, ctx: QueryContext, sql: str) -> RunOutcome:
        self.calls.append(("run", sql))
        if sql in self.run_outcomes:
            return self.run_outcomes[sql]
        result = QueryResult(result_id=str(uuid.uuid4()), columns=[], rows=[], truncated=False, duration_s=0.01)
        return RunOutcome(status="ok", reason=None, final_sql=sql, rows_scanned_estimate=100, result=result,
                          run_id=uuid.uuid4())

    async def record_approval(self, ctx: QueryContext, sql: str, approved_by: uuid.UUID) -> uuid.UUID:
        self.approvals.append((sql, approved_by))
        return uuid.uuid4()

import json
import uuid

import pytest

from selectai.agent.tools import PAUSING_TOOLS, TOOL_DEFINITIONS, ToolContext, execute_tool
from selectai.connections.registry import AccessPolicy
from selectai.query.results import QueryResult, ResultColumn
from selectai.query.service import CheckOutcome, QueryContext, RunOutcome
from tests.fakes import FakeQueryService
from tests.fixtures.catalog import catalog_from_files

SQL = "SELECT mill_code FROM mills"


def tool_context(service: FakeQueryService) -> ToolContext:
    catalog = catalog_from_files("plant_db")
    query = QueryContext(user_id=uuid.uuid4(), role="admin", connection=catalog.connection, catalog=catalog,
                         policy=AccessPolicy(None, frozenset(), 5_000_000), conversation_id=None)
    return ToolContext(query=query, service=service)


def result_of(rows: list[list], duration_s: float = 0.42, truncated: bool = False) -> QueryResult:
    return QueryResult(result_id="r1", columns=[ResultColumn(name="mill_code", type="text")], rows=rows,
                       truncated=truncated, duration_s=duration_s)


def run_outcome(status: str, result: QueryResult | None = None, reason: str | None = None,
                estimate: int | None = 100) -> RunOutcome:
    return RunOutcome(status=status, reason=reason, final_sql=SQL, rows_scanned_estimate=estimate, result=result,
                      run_id=uuid.uuid4())


async def run_sql(outcome: RunOutcome):
    return await execute_tool("run_sql", {"sql": SQL}, tool_context(FakeQueryService(run_outcomes={SQL: outcome})))


def test_tools_come_in_the_fixed_order():
    assert [t["name"] for t in TOOL_DEFINITIONS] == [
        "search_schema", "describe_tables", "sample_values", "ask_user", "check_sql", "request_go_ahead", "run_sql",
    ]


def test_every_tool_is_strict_and_only_the_last_is_cached():
    assert all(t["strict"] is True for t in TOOL_DEFINITIONS)
    assert [("cache_control" in t) for t in TOOL_DEFINITIONS] == [False] * 6 + [True]
    assert TOOL_DEFINITIONS[-1]["cache_control"] == {"type": "ephemeral"}


async def test_search_schema_finds_the_glossary_term():
    out = await execute_tool("search_schema", {"terms": ["scrap"]}, tool_context(FakeQueryService()))
    assert not out.is_error
    assert [e["term"] for e in json.loads(out.content)["glossary"]] == ["scrap"]
    assert out.step_label.startswith("Read schema · ")


async def test_invalid_input_is_an_error():
    out = await execute_tool("search_schema", {"term": "x"}, tool_context(FakeQueryService()))
    assert out.is_error


async def test_unknown_tool_is_an_error():
    out = await execute_tool("drop_table", {}, tool_context(FakeQueryService()))
    assert out.is_error
    assert "drop_table" in out.content


async def test_run_sql_labels_duration_and_rows():
    out = await run_sql(run_outcome("ok", result_of([["M1"], ["M2"], ["M3"], ["M4"]])))
    assert not out.is_error
    assert out.step_label == "Ran it · 0.42 s, 4 rows"


async def test_run_sql_shows_claude_50_rows_and_attaches_the_result():
    result = result_of([[f"M{i}"] for i in range(120)])
    out = await run_sql(run_outcome("ok", result))
    content = json.loads(out.content)
    assert len(content["rows"]) == 50
    assert content["row_count"] == 120
    assert out.result == result


async def test_run_sql_over_the_limit_points_to_request_go_ahead():
    out = await run_sql(run_outcome("needs_approval", reason="over the limit", estimate=12_000_000))
    assert out.is_error
    assert "request_go_ahead" in out.content
    assert out.step_label == "Needs your go-ahead"


async def test_describe_tables_lists_unknown_names():
    out = await execute_tool("describe_tables", {"tables": ["coils", "payroll"]}, tool_context(FakeQueryService()))
    content = json.loads(out.content)
    assert content["unknown"] == ["payroll"]
    assert [t["name"] for t in content["tables"]] == ["coils"]
    assert out.step_label is None


async def test_sample_values_sends_a_distinct_query_through_the_service():
    fake = FakeQueryService()
    out = await execute_tool("sample_values", {"table": "mills", "column": "mill_code"}, tool_context(fake))
    assert not out.is_error
    [(method, sql)] = fake.calls
    assert method == "run"
    assert "DISTINCT" in sql and "LIMIT 20" in sql


async def test_sample_values_rejects_an_unknown_column_without_a_query():
    fake = FakeQueryService()
    out = await execute_tool("sample_values", {"table": "mills", "column": "nope"}, tool_context(fake))
    assert out.is_error
    assert fake.calls == []


# Beyond the plan's cases.

def test_pausing_tools():
    assert PAUSING_TOOLS == frozenset({"ask_user", "request_go_ahead"})


async def test_run_sql_one_row_is_singular():
    out = await run_sql(run_outcome("ok", result_of([["M1"]], duration_s=0.05)))
    assert out.step_label == "Ran it · 0.05 s, 1 row"


async def test_run_sql_truncated_says_first_1000():
    out = await run_sql(run_outcome("ok", result_of([["M"]] * 1000, duration_s=1.5, truncated=True)))
    assert out.step_label == "Ran it · 1.50 s, 1,000 rows (first 1,000)"


async def test_run_sql_over_the_limit_names_the_estimate_and_the_limit():
    out = await run_sql(run_outcome("needs_approval", reason="over the limit", estimate=12_000_000))
    message = json.loads(out.content)["error"]
    assert "12,000,000" in message and "5,000,000" in message


@pytest.mark.parametrize("status, label", [
    ("rejected", "Checked it · rejected"),
    ("timeout", "Ran it · timed out"),
    ("error", "Ran it · failed"),
])
async def test_run_sql_failures_carry_the_reason(status, label):
    out = await run_sql(run_outcome(status, reason="the reason given"))
    assert out.is_error
    assert out.step_label == label
    assert "the reason given" in out.content
    assert out.result is None


async def test_check_sql_reports_the_estimate():
    outcome = CheckOutcome(status="needs_approval", reason="over", final_sql=SQL, sql_hash="h",
                           rows_scanned_estimate=12_000_000, estimated_seconds=120.0, scan_limit=5_000_000,
                           tables=["mills"], approved=False, run_id=uuid.uuid4())
    fake = FakeQueryService(check_outcomes={SQL: outcome})
    out = await execute_tool("check_sql", {"sql": SQL}, tool_context(fake))
    assert json.loads(out.content) == {
        "status": "needs_approval", "reason": "over", "rows_scanned_estimate": 12_000_000,
        "estimated_time": "about 2 minutes", "scan_limit": 5_000_000, "over_limit": True,
    }
    assert out.step_label == "Checked it"
    assert fake.calls == [("check", SQL)]


async def test_check_sql_rejected_label():
    outcome = CheckOutcome(status="rejected", reason="Only SELECT", final_sql=None, sql_hash=None,
                           rows_scanned_estimate=None, estimated_seconds=None, scan_limit=5_000_000,
                           tables=[], approved=False, run_id=uuid.uuid4())
    out = await execute_tool("check_sql", {"sql": SQL}, tool_context(FakeQueryService(check_outcomes={SQL: outcome})))
    content = json.loads(out.content)
    assert out.step_label == "Checked it · rejected"
    assert content["over_limit"] is False and content["estimated_time"] is None


async def test_sample_values_returns_the_values():
    sample_sql = "SELECT DISTINCT mill_code FROM mills ORDER BY mill_code LIMIT 20"
    fake = FakeQueryService(run_outcomes={sample_sql: run_outcome("ok", result_of([["M1"], ["M2"]]))})
    out = await execute_tool("sample_values", {"table": "mills", "column": "mill_code"}, tool_context(fake))
    assert json.loads(out.content) == {"table": "mills", "column": "mill_code", "values": ["M1", "M2"]}
    assert out.step_label is None
    assert out.result is None  # a sample is not a result the answer can show


async def test_sample_values_rejects_an_unknown_table():
    fake = FakeQueryService()
    out = await execute_tool("sample_values", {"table": "payroll", "column": "salary"}, tool_context(fake))
    assert out.is_error
    assert fake.calls == []


async def test_pausing_tools_are_not_run_here():
    out = await execute_tool("ask_user", {"question": "Which?", "options": []}, tool_context(FakeQueryService()))
    assert out.is_error

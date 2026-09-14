"""The seven tools Claude can call: their definitions for the API, and how the five non-pausing ones run.

ask_user and request_go_ahead pause the turn, so the loop handles them, not execute_tool.
"""

import json
from dataclasses import asdict, dataclass

from pydantic import BaseModel, ValidationError
from sqlglot import exp

from selectai.agent.specs import strict_schema
from selectai.agent.tool_inputs import (
    AskUserInput,
    CheckSqlInput,
    DescribeTablesInput,
    RequestGoAheadInput,
    RunSqlInput,
    SampleValuesInput,
    SearchSchemaInput,
)
from selectai.catalog.search import search_schema
from selectai.query.estimate import describe_duration
from selectai.query.results import QueryResult, preview
from selectai.query.service import QueryContext, QueryService

PREVIEW_ROWS = 50  # Claude sees at most this many rows of any result
SAMPLE_VALUES = 20

_TOOLS: list[tuple[str, type[BaseModel], str]] = [
    (
        "search_schema",
        SearchSchemaInput,
        "Find the tables, columns and business terms that match words from the question. Returns the matching tables "
        "with their descriptions, the columns that matched, how strong each match is, and glossary entries for the "
        "terms. Call it first, with the question's key words, before describing tables or writing SQL.",
    ),
    (
        "describe_tables",
        DescribeTablesInput,
        "Get the full detail of named tables: description, approximate row count, and every column with its type, "
        "primary key flag, the column it references, and description. Call it before writing SQL on those tables; "
        "never guess a column name. Names that aren't tables come back under unknown.",
    ),
    (
        "sample_values",
        SampleValuesInput,
        "List up to 20 distinct values of one column, sorted. Use it to see how a filter value is really written "
        "(for example whether Mill 3 is stored as 'M3' or 'Mill 3') before putting it in a WHERE clause.",
    ),
    (
        "ask_user",
        AskUserInput,
        "Ask the user to pick one of 2 to 4 readings of the question, when a term has more than one meaning in the "
        "glossary or the question could be read in ways that change the answer. Each option has a short label, a "
        "one-line detail and the tables it would use. The turn pauses until the user replies. Don't ask when one "
        "reading is clearly meant.",
    ),
    (
        "check_sql",
        CheckSqlInput,
        "Check a read-only SELECT without running it: whether it passes the safety checks, about how many rows it "
        "would scan, how long that would take, and whether it is over the user's scan limit. Use it before run_sql "
        "when a query might scan a lot of rows.",
    ),
    (
        "request_go_ahead",
        RequestGoAheadInput,
        "Ask the user to approve a query that is over their scan limit. Give the exact SQL, a one-line reason the "
        "large scan is needed, and a narrower query with a short label (for example 'Last 30 days only') that the "
        "user can pick instead. The turn pauses until the user decides. Use it only for SQL that check_sql or run_sql "
        "reported as over the limit.",
    ),
    (
        "run_sql",
        RunSqlInput,
        "Run a read-only SELECT (CTEs and UNION allowed). Returns up to 50 rows, the total row count, column stats "
        "and a result_id for the final answer; at most 1,000 rows are kept. A query over the scan limit is refused "
        "until the user approves that exact SQL through request_go_ahead.",
    ),
]

TOOL_DEFINITIONS: list[dict] = [
    {
        "name": name,
        "description": description,
        "input_schema": strict_schema(model),
        "strict": True,
    }
    for name, model, description in _TOOLS
]
# The API caches the prompt in the order tools, system, messages: a breakpoint here caches every tool definition.
TOOL_DEFINITIONS[-1]["cache_control"] = {"type": "ephemeral"}

PAUSING_TOOLS = frozenset({"ask_user", "request_go_ahead"})

_INPUTS = {name: model for name, model, _ in _TOOLS}


@dataclass(frozen=True)
class ToolContext:
    query: QueryContext
    service: QueryService


@dataclass
class ToolOutput:
    content: str  # JSON text
    is_error: bool
    step_label: str | None  # None: no step chip
    result: QueryResult | None  # set when run_sql produced a result the answer can show


async def execute_tool(name: str, raw_input: dict, tctx: ToolContext) -> ToolOutput:
    """Run one of the five non-pausing tools. An unknown tool or invalid input gives an error output."""
    handler = _HANDLERS.get(name)
    if handler is None:
        return _error(f"Unknown tool: {name}.")
    try:
        args = _INPUTS[name].model_validate(raw_input)
    except ValidationError as e:
        problems = "; ".join(
            f"{'.'.join(map(str, err['loc'])) or 'input'}: {err['msg']}"
            for err in e.errors()
        )
        return _error(f"Invalid input for {name}. {problems}")
    return await handler(args, tctx)


async def _search_schema(args: SearchSchemaInput, tctx: ToolContext) -> ToolOutput:
    found = search_schema(tctx.query.catalog, args.terms)
    n = len(found.tables)
    label = f"Read schema · {n} {'table' if n == 1 else 'tables'} matched"
    return _ok(asdict(found), label)


async def _describe_tables(args: DescribeTablesInput, tctx: ToolContext) -> ToolOutput:
    by_name = {t.name: t for t in tctx.query.catalog.tables}
    names = list(dict.fromkeys(args.tables))
    tables = [
        {
            "name": t.name,
            "description": t.description,
            "row_count_estimate": t.row_count_estimate,
            "columns": [
                {
                    "name": c.name,
                    "type": c.data_type,
                    "primary_key": c.is_primary_key,
                    "references": c.references,
                    "description": c.description,
                }
                for c in t.columns
            ],
        }
        for t in (by_name[n] for n in names if n in by_name)
    ]
    return _ok(
        {"tables": tables, "unknown": [n for n in names if n not in by_name]}, None
    )


async def _sample_values(args: SampleValuesInput, tctx: ToolContext) -> ToolOutput:
    table = next((t for t in tctx.query.catalog.tables if t.name == args.table), None)
    if table is None or args.column not in {c.name for c in table.columns}:
        return _error(
            f"{args.table}.{args.column} isn't a column you can query. "
            "Use search_schema or describe_tables to find the right name."
        )
    # Both names are checked against the catalog above, so they are safe to build SQL from. Parsing them in the
    # connection's dialect too keeps sqlglot from adding NULLS FIRST to carry over its own default null order.
    d = tctx.query.connection.dialect
    sql = (
        exp.select(args.column, dialect=d)
        .distinct()
        .from_(args.table, dialect=d)
        .order_by(args.column, dialect=d)
        .limit(SAMPLE_VALUES)
        .sql(dialect=d)
    )
    outcome = await tctx.service.run(tctx.query, sql)
    if outcome.status != "ok":
        return _error(outcome.reason or "The sample query didn't run.")
    values = [row[0] for row in outcome.result.rows]
    return _ok({"table": args.table, "column": args.column, "values": values}, None)


async def _check_sql(args: CheckSqlInput, tctx: ToolContext) -> ToolOutput:
    o = await tctx.service.check(tctx.query, args.sql)
    content = {
        "status": o.status,
        "reason": o.reason,
        "rows_scanned_estimate": o.rows_scanned_estimate,
        "estimated_time": describe_duration(o.estimated_seconds)
        if o.estimated_seconds is not None
        else None,
        "scan_limit": o.scan_limit,
        "over_limit": o.rows_scanned_estimate is not None
        and o.rows_scanned_estimate > o.scan_limit,
    }
    return _ok(
        content, "Checked it · rejected" if o.status == "rejected" else "Checked it"
    )


async def _run_sql(args: RunSqlInput, tctx: ToolContext) -> ToolOutput:
    o = await tctx.service.run(tctx.query, args.sql)
    if o.status == "ok":
        result = o.result
        n = len(result.rows)
        label = (
            f"Ran it · {result.duration_s:.2f} s, {n:,} {'row' if n == 1 else 'rows'}"
        )
        if result.truncated:
            label += " (first 1,000)"
        return ToolOutput(
            json.dumps(preview(result, PREVIEW_ROWS)), False, label, result
        )
    if o.status == "needs_approval":
        message = (
            f"This query would scan about {o.rows_scanned_estimate:,} rows, over the scan limit of "
            f"{tctx.query.policy.scan_limit:,}. Call request_go_ahead with this SQL, a one-line reason, "
            "and a narrower query."
        )
        return _error(message, "Needs your go-ahead")
    labels = {
        "rejected": "Checked it · rejected",
        "timeout": "Ran it · timed out",
        "error": "Ran it · failed",
    }
    return _error(o.reason or "The query failed.", labels[o.status])


_HANDLERS = {
    "search_schema": _search_schema,
    "describe_tables": _describe_tables,
    "sample_values": _sample_values,
    "check_sql": _check_sql,
    "run_sql": _run_sql,
}


def _ok(content: dict, step_label: str | None) -> ToolOutput:
    return ToolOutput(json.dumps(content), False, step_label, None)


def _error(message: str, step_label: str | None = None) -> ToolOutput:
    return ToolOutput(json.dumps({"error": message}), True, step_label, None)

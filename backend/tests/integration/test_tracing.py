"""Tracing: turns, model calls, tool calls and queries leave spans, and no span carries SQL."""

import uuid

import pytest
import redis.asyncio as aioredis
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from selectai.appdb.session import session_factory
from selectai.config import get_settings
from selectai.connections.registry import AccessPolicy, get_connection, seed_connections
from selectai.query.dispatch import InlineDispatcher
from selectai.query.service import QueryContext, QueryService
from selectai.query.store import ResultStore
from tests.fixtures.agent import QUESTION, SQL, TODAY, happy_script, ran
from tests.fixtures.catalog import catalog_from_files

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def exporter() -> InMemorySpanExporter:
    """Finished spans, collected in memory. The global provider can be set once per process, so reuse one if set."""
    provider = trace.get_tracer_provider()
    if not isinstance(provider, TracerProvider):
        provider = TracerProvider()
        trace.set_tracer_provider(provider)
    exporter = InMemorySpanExporter()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    return exporter


@pytest.fixture
def spans(exporter) -> InMemorySpanExporter:
    exporter.clear()
    return exporter


def everything_recorded(span) -> str:
    """Every attribute value, event and status description of a span, as one string."""
    parts = [str(v) for v in span.attributes.values()]
    parts += [str(e.name) + str(dict(e.attributes or {})) for e in span.events]
    parts.append(span.status.description or "")
    return " ".join(parts)


async def test_a_turn_leaves_turn_model_call_and_tool_spans(make_agent, spans):
    s = await make_agent(happy_script(), run_outcomes={SQL: ran()})

    await s.agent.first_turn(s.cid, QUESTION, s.tctx, TODAY)

    finished = spans.get_finished_spans()
    names = [span.name for span in finished]
    assert (
        names.count("agent.turn"),
        names.count("agent.model_call"),
        names.count("agent.tool"),
    ) == (1, 3, 2)
    [turn] = [span for span in finished if span.name == "agent.turn"]
    assert turn.attributes["input_tokens"] > 0
    assert turn.attributes["status"] == "answered"
    assert turn.attributes["model_calls"] == 3
    assert turn.attributes["conversation_id"] == str(s.cid)
    assert turn.attributes["connection_id"] == "plant_db"
    assert all(
        span.parent.span_id == turn.context.span_id
        for span in finished
        if span.name != "agent.turn"
    )
    tool_names = [
        span.attributes["name"] for span in finished if span.name == "agent.tool"
    ]
    assert tool_names == ["search_schema", "run_sql"]
    assert all("SELECT" not in everything_recorded(span) for span in finished)


async def test_a_failure_records_only_the_exception_type(make_agent, spans):
    s = await make_agent([RuntimeError("SELECT secret FROM vault")])

    await s.agent.first_turn(s.cid, QUESTION, s.tctx, TODAY)

    finished = spans.get_finished_spans()
    [turn] = [span for span in finished if span.name == "agent.turn"]
    [call] = [span for span in finished if span.name == "agent.model_call"]
    assert turn.attributes["status"] == "failed"
    assert call.status.description == "RuntimeError"
    assert all("SELECT" not in everything_recorded(span) for span in finished)


@pytest.fixture
async def service_and_context(db):
    await seed_connections(db, get_settings())
    settings = get_settings()
    sf = session_factory(db.bind)
    redis = aioredis.Redis.from_url(settings.redis_url)
    service = QueryService(
        sf, ResultStore(redis, sf, ttl_s=60), settings, InlineDispatcher(sf, settings)
    )
    ctx = QueryContext(
        user_id=uuid.uuid4(),
        role="admin",
        connection=await get_connection(db, "plant_db"),
        catalog=catalog_from_files("plant_db"),
        policy=AccessPolicy(None, frozenset(), 5_000_000),
        conversation_id=None,
    )
    yield service, ctx
    await redis.aclose()


async def test_a_query_run_span_has_its_numbers_but_no_sql(service_and_context, spans):
    service, ctx = service_and_context

    await service.run(ctx, "SELECT mill_code FROM mills ORDER BY mill_id")

    [span] = [span for span in spans.get_finished_spans() if span.name == "query.run"]
    attrs = span.attributes
    assert (attrs["connection_id"], attrs["status"], attrs["rows_returned"]) == (
        "plant_db",
        "ok",
        4,
    )
    assert (
        attrs["duration_s"] >= 0
        and attrs["rows_scanned_estimate"] >= 0
        and attrs["sql_hash"]
    )
    assert "SELECT" not in everything_recorded(span)


async def test_a_rejected_query_run_span_has_no_sql(service_and_context, spans):
    service, ctx = service_and_context

    await service.run(ctx, "DELETE FROM mills")

    [span] = [span for span in spans.get_finished_spans() if span.name == "query.run"]
    assert span.attributes["status"] == "rejected"
    assert "DELETE" not in everything_recorded(span)

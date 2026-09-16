"""OpenTelemetry tracing: a span for each agent turn, model call, tool call and query, sent to Jaeger over OTLP.

Spans never carry SQL text or result values; the SQL is in query_runs. That is also why a span ended by an
exception records only the exception's type: exception messages can quote SQL.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import Span, Status, StatusCode

from selectai.config import Settings

tracer = trace.get_tracer("selectai")


def setup_tracing(settings: Settings, service_name: str) -> None:
    """Send spans to the OTLP endpoint (Jaeger) when tracing is enabled. Call once, at process start."""
    if not settings.tracing_enabled:
        return
    provider = TracerProvider(resource=Resource.create({"service.name": service_name}))
    provider.add_span_processor(
        BatchSpanProcessor(
            OTLPSpanExporter(endpoint=settings.otlp_endpoint, insecure=True)
        )
    )
    trace.set_tracer_provider(provider)


@contextmanager
def traced(span_name: str, /, **attributes: Any) -> Iterator[Span]:
    """Start a span as the current one. An exception that ends it marks it failed with only the exception's type.

    span_name is positional-only so that an attribute can be called `name` (a tool span's tool name).
    """
    with tracer.start_as_current_span(
        span_name, record_exception=False, set_status_on_exception=False
    ) as span:
        set_attributes(span, **attributes)
        try:
            yield span
        except Exception as e:
            span.set_status(Status(StatusCode.ERROR, type(e).__name__))
            raise


def set_attributes(span: Span, **attributes: Any) -> None:
    """Set the attributes that have a value. OpenTelemetry has no null, so None means leave it out."""
    span.set_attributes({k: v for k, v in attributes.items() if v is not None})

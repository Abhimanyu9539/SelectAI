"""The one-line insight under a report: one small model call about the report's latest result."""

import json
import re

import anthropic

from selectai.agent.gateway import call_model
from selectai.agent.specs import ChartSpec
from selectai.config import Settings
from selectai.query.results import QueryResult, preview

INSIGHT_SYSTEM = (
    "You write the one-line insight shown under a report on a plant dashboard. Read the report's latest data and "
    "write one plain sentence, under 200 characters, about the most notable thing in it: the largest or smallest "
    "value, a clear change, or one item far from the rest. Use only numbers that appear in the data, or simple sums "
    "and differences of them, with their units. No greeting, no markdown, no SQL."
)
MAX_CHARS = 200
# Quotes around the whole line. A line that quotes something inside, like a downtime reason, is left alone.
QUOTED = re.compile(r'["“]([^"“”]*)["”]')


async def write_insight(
    client: anthropic.AsyncAnthropic, report_name: str, chart: ChartSpec | None, result: QueryResult, settings: Settings
) -> str | None:
    return parse_insight(await call_model(client, build_insight_request(report_name, chart, result, settings)))


def build_insight_request(report_name: str, chart: ChartSpec | None, result: QueryResult, settings: Settings) -> dict:
    """Keyword arguments for call_model. At most preview_rows rows are sent."""
    shown_as = chart and {"type": chart.type, "x": chart.x, "y": [s.column for s in chart.y], "y_unit": chart.y_unit}
    data = {"report": report_name, "chart": shown_as, **preview(result, settings.preview_rows)}
    request = {
        "model": settings.agent_model,
        "max_tokens": settings.insight_max_tokens,
        "system": INSIGHT_SYSTEM,
        "messages": [{"role": "user", "content": json.dumps(data)}],
        "output_config": {"effort": settings.insight_effort},
    }
    if settings.agent_fallback_model:
        request["extra_body"] = {"fallbacks": [{"model": settings.agent_fallback_model}]}
    return request


def parse_insight(message: anthropic.types.Message) -> str | None:
    """The reply's first line, or None without a usable one. Cut off by max_tokens, it could end inside a number."""
    if message.stop_reason in ("refusal", "max_tokens"):
        return None
    text = "".join(b.text for b in message.content if b.type == "text").strip()
    line = text.split("\n")[0].strip()
    if quoted := QUOTED.fullmatch(line):
        line = quoted[1].strip()
    if len(line) > MAX_CHARS:
        line = line[:MAX_CHARS].rsplit(" ", 1)[0] + "…"
    return line or None

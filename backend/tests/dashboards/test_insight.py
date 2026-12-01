"""The one-line insight under a report: what is sent to Claude, and what is kept of the reply."""

import json

import pytest

from selectai.agent.specs import ChartSpec
from selectai.config import Settings
from selectai.dashboards.insight import INSIGHT_SYSTEM, build_insight_request, parse_insight, write_insight
from selectai.query.results import QueryResult, build_result
from tests.fakes import FakeAnthropic, msg

SETTINGS = Settings(_env_file=None)
LINE = "Mill 3 had the most downtime."
CHART = ChartSpec(
    type="bar",
    title="Downtime per mill",
    x="mill",
    y=[{"column": "minutes", "label": "Minutes", "style": "solid"}],
    split_by=None,
    y_unit="min",
    highlight=None,
    reason="bar, because it compares mills",
)


def result_of(rows: int) -> QueryResult:
    return build_result(["mill", "minutes"], [(f"Mill {i}", i) for i in range(rows)], truncated=False, duration_s=0.1)


def request_for(chart: ChartSpec | None = CHART, rows: int = 4, settings: Settings = SETTINGS) -> dict:
    return build_insight_request("Downtime per mill", chart, result_of(rows), settings)


def sent(request: dict) -> dict:
    """The data in the request's only message."""
    (message,) = request["messages"]
    assert message["role"] == "user"
    return json.loads(message["content"])


def reply(*texts: str, stop_reason: str = "end_turn"):
    return msg(*[{"type": "text", "text": t} for t in texts], stop_reason=stop_reason)


def test_the_request_is_a_plain_low_effort_call():
    request = request_for()

    assert request.keys() == {"model", "max_tokens", "system", "messages", "output_config", "extra_body"}
    assert (request["model"], request["max_tokens"]) == (SETTINGS.agent_model, 2000)
    assert request["system"] == INSIGHT_SYSTEM
    assert request["output_config"] == {"effort": "low"}
    assert request["extra_body"] == {"fallbacks": [{"model": SETTINGS.agent_fallback_model}]}


def test_no_fallback_is_sent_when_none_is_set():
    assert "extra_body" not in request_for(settings=SETTINGS.model_copy(update={"agent_fallback_model": ""}))


def test_at_most_50_rows_are_sent():
    data = sent(request_for(rows=120))

    assert (len(data["rows"]), data["row_count"]) == (50, 120)


@pytest.mark.parametrize(
    "chart, expected",
    [(CHART, {"type": "bar", "x": "mill", "y": ["minutes"], "y_unit": "min"}), (None, None)],
    ids=["chart", "table only"],
)
def test_the_report_and_its_chart_are_named(chart, expected):
    data = sent(request_for(chart))

    assert (data["report"], data["chart"]) == ("Downtime per mill", expected)


@pytest.mark.parametrize(
    "texts, expected",
    [
        ([f'"{LINE}"\nMore text'], LINE),
        ([f"\n  “{LINE}” \n"], LINE),
        (["Mill 3 had ", "the most downtime."], LINE),
        (['"Roll change" caused the most downtime.'], '"Roll change" caused the most downtime.'),
        (['"Roll change" took longer than "Power cut"'], '"Roll change" took longer than "Power cut"'),
        ([""], None),
        ([' "" \n'], None),
        ([], None),
    ],
    ids=["first line", "curly quotes", "two blocks", "quoted start", "quoted start and end", "empty", "quotes", "none"],
)
def test_the_first_line_is_kept_without_the_quotes_around_it(texts, expected):
    assert parse_insight(reply(*texts)) == expected


def test_a_long_line_is_cut_between_words():
    line = parse_insight(reply("downtime " * 33 + "ended."))

    assert line == "downtime " * 21 + "downtime…"
    assert len(line) <= 201


@pytest.mark.parametrize("stop_reason", ["refusal", "max_tokens"])
def test_an_unfinished_reply_is_dropped(stop_reason):
    """Cut off by the token limit, a line could end in the middle of a number."""
    assert parse_insight(reply("Mill 3 lost 12", stop_reason=stop_reason)) is None


async def test_write_insight_sends_the_request_and_reads_the_reply():
    client, result = FakeAnthropic([reply(LINE)]), result_of(4)

    assert await write_insight(client, "Downtime per mill", CHART, result, SETTINGS) == LINE
    assert client.requests == [build_insight_request("Downtime per mill", CHART, result, SETTINGS)]

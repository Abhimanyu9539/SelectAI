"""The final answer Claude returns (AnswerSpec), its JSON schema for the API, and the checks run on it."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError


class SeriesSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    column: str
    label: str
    style: Literal["solid", "dashed"]


class HighlightSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule: Literal["lowest y", "highest y", "last point"]
    column: str
    note: str  # "6 Dec · Mill 3 roll change"


class ChartSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["line", "bar", "area", "table", "kpi"]
    title: str
    x: str | None
    y: list[SeriesSpec]
    split_by: str | None
    y_unit: str | None
    highlight: HighlightSpec | None
    reason: str  # "line, because the x-axis is a date"


class AnswerSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str  # conversation title
    answer: str  # 2 to 4 sentences with the key numbers
    result_id: str | None
    chart: ChartSpec | None
    follow_ups: list[str] = Field(min_length=3, max_length=3)
    tables_used: list[str]


# Structured outputs reject these keywords; Pydantic still checks the limits after parsing.
_UNSUPPORTED = {"title", "default", "minItems", "maxItems", "minLength", "maxLength", "minimum", "maximum"}


def strict_schema(model: type[BaseModel]) -> dict:
    """The model's JSON schema as the API wants it: closed objects, every property required, no unsupported keywords."""
    return _strict(model.model_json_schema())


def _strict(node):
    if isinstance(node, list):
        return [_strict(item) for item in node]
    if not isinstance(node, dict):
        return node
    out = {}
    for key, value in node.items():
        if key in ("properties", "$defs"):  # their keys are names (a property may be called "title"), not keywords
            out[key] = {name: _strict(sub) for name, sub in value.items()}
        elif key not in _UNSUPPORTED:
            out[key] = _strict(value)
    if out.get("type") == "object":
        out["additionalProperties"] = False
        out["required"] = list(out.get("properties", {}))
    return out


class AnswerInvalid(Exception):
    """The final answer can't be shown. The message says what to fix, so it can go back to Claude."""


def validate_answer(text: str, results: dict[str, list[str]]) -> AnswerSpec:
    """Parse Claude's final answer. `results` maps each result_id in this conversation to its column names."""
    try:
        answer = AnswerSpec.model_validate_json(text)
    except ValidationError as e:
        problems = "; ".join(f"{'.'.join(map(str, err['loc'])) or 'answer'}: {err['msg']}" for err in e.errors())
        raise AnswerInvalid(f"The answer doesn't fit the answer schema. {problems}") from e

    if answer.result_id is None:
        if answer.chart is not None:
            raise AnswerInvalid("chart is set but result_id is null. Set result_id to the result the chart shows, or set chart to null.")
        return answer

    if answer.result_id not in results:
        known = ", ".join(results) or "none yet"
        raise AnswerInvalid(f"result_id '{answer.result_id}' isn't a result in this conversation. Known results: {known}.")

    if answer.chart is not None:
        columns = results[answer.result_id]
        problems = chart_problems(answer.chart, columns)
        if problems:
            raise AnswerInvalid(
                f"The chart doesn't fit result {answer.result_id}. {' '.join(problems)} "
                f"Its columns are: {', '.join(columns)}."
            )
    return answer


def chart_problems(chart: ChartSpec, columns: list[str]) -> list[str]:
    """One message for each column the chart names that isn't in the result's columns. Empty means the chart fits."""
    missing = [name for name in dict.fromkeys(_chart_columns(chart)) if name not in columns]
    return [f"Column '{name}' isn't in this result." for name in missing]


def _chart_columns(chart: ChartSpec) -> list[str]:
    """Every column the chart names: x, each y series, split_by and the highlight."""
    names = [chart.x, *(series.column for series in chart.y), chart.split_by]
    if chart.highlight is not None:
        names.append(chart.highlight.column)
    return [name for name in names if name is not None]

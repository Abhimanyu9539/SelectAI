"""The grader: does the agent's result hold the same data as the reference result?

Column names and column order never matter. Row order matters only for an ordered case.
"""

from collections import Counter
from dataclasses import dataclass

from selectai.agent.specs import AnswerSpec
from selectai.evals.format import ExpectChart
from selectai.query.results import JsonValue, QueryResult


@dataclass
class Grade:
    passed: bool
    reason: str


def normalize_value(v: JsonValue) -> JsonValue:
    """Numbers to 2 decimals, text without case or outer spaces, so 1.004 matches 1.0 and 'Mill 3' matches 'mill 3 '."""
    if isinstance(v, (int, float)) and not isinstance(v, bool):  # a bool is an int
        return round(float(v), 2)
    if isinstance(v, str):
        return v.strip().casefold()
    return v


def _same(expected: list, actual: list, ordered: bool) -> bool:
    """Equal in order when ordered; otherwise the same values, each the same number of times, in any order.

    Counting compares like sorted lists do, but works when a list mixes types (None, numbers, text) that can't be sorted.
    """
    return expected == actual if ordered else Counter(expected) == Counter(actual)


def _normalized_rows(r: QueryResult) -> list[tuple]:
    return [tuple(normalize_value(v) for v in row) for row in r.rows]


def grade_result(expected: QueryResult, actual: QueryResult, ordered: bool) -> Grade:
    if actual.truncated:
        return Grade(False, "truncated")
    if len(actual.rows) != len(expected.rows):
        return Grade(False, f"row count {len(actual.rows)} != {len(expected.rows)}")

    expected_rows, actual_rows = _normalized_rows(expected), _normalized_rows(actual)
    actual_columns = [
        [row[j] for row in actual_rows] for j in range(len(actual.columns))
    ]
    mapped: list[
        int
    ] = []  # mapped[i]: the actual column that matches expected column i, a different one for each
    for i, column in enumerate(expected.columns):
        values = [row[i] for row in expected_rows]
        match = next(
            (
                j
                for j, other in enumerate(actual_columns)
                if j not in mapped and _same(values, other, ordered)
            ),
            None,
        )
        if match is None:
            return Grade(False, f"no column matches {column.name}")
        mapped.append(match)

    # Each column can match on its own while the rows pair the values up differently.
    projected = [tuple(row[j] for j in mapped) for row in actual_rows]
    if not _same(expected_rows, projected, ordered):
        return Grade(False, "rows differ")
    return Grade(True, "ok")


def grade_no_data(actual: QueryResult | None) -> Grade:
    """Passes when there's no result, no rows, or only zeros and nulls (a SUM or COUNT over nothing)."""
    if actual is None or all(v is None or v == 0 for row in actual.rows for v in row):
        return Grade(True, "ok")
    return Grade(False, "expected no data")


def grade_chart(answer: AnswerSpec, previous_result_id: str | None, expect: ExpectChart) -> Grade:
    """Passes on the expected chart type, for the result of the answer before it. No chart counts as a table."""
    actual = answer.chart.type if answer.chart else "none"
    if actual != expect.type and not (actual == "none" and expect.type == "table"):
        return Grade(False, f"chart type {actual} != {expect.type}")
    if answer.result_id is None:
        return Grade(False, "the answer has no result")
    if expect.same_result and answer.result_id != previous_result_id:
        return Grade(False, "the answer is for another result")
    return Grade(True, "ok")

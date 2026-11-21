"""chart_problems: which of the columns a chart names aren't in the result it shows."""

import pytest

from selectai.agent.specs import ChartSpec, chart_problems
from tests.fixtures.answers import GOOD_ANSWER, R1_COLUMNS


def chart(**changes) -> ChartSpec:
    return ChartSpec.model_validate({**GOOD_ANSWER["chart"], **changes})


def test_a_good_chart_has_no_problems():
    assert chart_problems(chart(), R1_COLUMNS) == []


@pytest.mark.parametrize(
    "changes",
    [
        {"x": "nope"},
        {"y": [{"column": "nope", "label": "Nope", "style": "solid"}]},
        {"split_by": "nope"},
        {"highlight": {"rule": "last point", "column": "nope", "note": "today"}},
    ],
    ids=["x", "y", "split_by", "highlight"],
)
def test_a_column_that_isnt_in_the_result_is_named(changes):
    assert chart_problems(chart(**changes), R1_COLUMNS) == ["Column 'nope' isn't in this result."]


def test_each_missing_column_is_named_once():
    c = chart(x="nope", split_by="nope", y=[{"column": "gone", "label": "Gone", "style": "solid"}])

    assert chart_problems(c, R1_COLUMNS) == [
        "Column 'nope' isn't in this result.",
        "Column 'gone' isn't in this result.",
    ]

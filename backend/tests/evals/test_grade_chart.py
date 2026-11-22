"""grade_chart: did a chart change asked in words give the right chart, on the same result?"""

import pytest

from selectai.agent.specs import AnswerSpec
from selectai.evals.format import ExpectChart
from selectai.evals.grade import Grade, grade_chart
from tests.fixtures.answers import GOOD_ANSWER


def answer(chart_type: str | None, result_id: str | None = "r1") -> AnswerSpec:
    chart = None if chart_type is None else {**GOOD_ANSWER["chart"], "type": chart_type}
    return AnswerSpec.model_validate({**GOOD_ANSWER, "result_id": result_id, "chart": chart})


def test_the_asked_type_on_the_same_result_passes():
    assert grade_chart(answer("bar"), "r1", ExpectChart(type="bar")) == Grade(True, "ok")


def test_another_type_fails():
    assert grade_chart(answer("line"), "r1", ExpectChart(type="bar")) == Grade(False, "chart type line != bar")


def test_a_new_result_fails_when_it_should_be_the_same():
    grade = grade_chart(answer("bar", "r2"), "r1", ExpectChart(type="bar"))
    assert grade == Grade(False, "the answer is for another result")


def test_a_new_result_passes_when_it_may_change():
    assert grade_chart(answer("bar", "r2"), "r1", ExpectChart(type="bar", same_result=False)).passed


@pytest.mark.parametrize("chart_type", ["table", None])
def test_a_table_is_a_table_chart_or_no_chart(chart_type):
    assert grade_chart(answer(chart_type), "r1", ExpectChart(type="table")).passed


def test_no_chart_fails_when_a_chart_was_asked_for():
    assert grade_chart(answer(None), "r1", ExpectChart(type="bar")) == Grade(False, "chart type none != bar")


def test_no_result_before_or_after_fails():
    # Otherwise two answers without data would pass as "table, same result".
    assert not grade_chart(answer(None, None), None, ExpectChart(type="table")).passed

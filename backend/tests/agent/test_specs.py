import copy
import json

import pytest

from selectai.agent.specs import AnswerInvalid, AnswerSpec, strict_schema, validate_answer
from tests.fixtures.answers import GOOD_ANSWER, R1_COLUMNS

REMOVED_KEYS = {"title", "default", "minItems", "maxItems", "minLength", "maxLength", "minimum", "maximum"}


def schema_nodes(node):
    """Every schema node under node, following $defs. Keys of `properties` and `$defs` are names, not keywords."""
    yield node
    for key, value in node.items():
        if key in ("properties", "$defs"):
            for sub in value.values():
                yield from schema_nodes(sub)
        elif isinstance(value, dict):
            yield from schema_nodes(value)
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, dict):
                    yield from schema_nodes(item)


def answer_with(**changes):
    answer = copy.deepcopy(GOOD_ANSWER)
    answer.update(changes)
    return answer


def chart_with(**changes):
    return answer_with(chart={**GOOD_ANSWER["chart"], **changes})


def check(answer):
    return validate_answer(json.dumps(answer), {"r1": R1_COLUMNS})


def test_strict_schema_closes_every_object_and_requires_every_property():
    nodes = list(schema_nodes(strict_schema(AnswerSpec)))
    objects = [n for n in nodes if n.get("type") == "object"]
    assert len(objects) == 4  # AnswerSpec, ChartSpec, SeriesSpec, HighlightSpec
    for node in objects:
        assert node["additionalProperties"] is False
        assert set(node["required"]) == set(node["properties"])


def test_strict_schema_drops_unsupported_keywords():
    for node in schema_nodes(strict_schema(AnswerSpec)):
        assert not REMOVED_KEYS & node.keys()


def test_good_answer_passes():
    answer = check(GOOD_ANSWER)
    assert isinstance(answer, AnswerSpec)
    assert answer.chart.x == "prod_date"


def test_two_follow_ups_are_rejected():
    with pytest.raises(AnswerInvalid):
        check(answer_with(follow_ups=GOOD_ANSWER["follow_ups"][:2]))


def test_unknown_result_id_is_rejected():
    with pytest.raises(AnswerInvalid, match="zzz"):
        check(answer_with(result_id="zzz"))


def test_unknown_x_column_is_rejected():
    with pytest.raises(AnswerInvalid, match="nope"):
        check(chart_with(x="nope"))


def test_chart_without_result_id_is_rejected():
    with pytest.raises(AnswerInvalid):
        check(answer_with(result_id=None))


def test_text_that_isnt_json_is_rejected():
    with pytest.raises(AnswerInvalid):
        validate_answer("not json", {"r1": R1_COLUMNS})


# Beyond the plan's cases.

def test_strict_schema_keeps_properties_named_title():
    schema = strict_schema(AnswerSpec)
    assert "title" in schema["properties"]
    assert "title" in schema["$defs"]["ChartSpec"]["properties"]


def test_answer_without_result_or_chart_passes():
    answer = check(answer_with(result_id=None, chart=None))
    assert answer.chart is None


def test_unknown_y_column_is_rejected():
    series = [{"column": "nope_y", "label": "Nope", "style": "dashed"}]
    with pytest.raises(AnswerInvalid, match="nope_y"):
        check(chart_with(y=series))


def test_unknown_split_by_column_is_rejected():
    with pytest.raises(AnswerInvalid, match="nope_split"):
        check(chart_with(split_by="nope_split"))


def test_unknown_highlight_column_is_rejected():
    highlight = {"rule": "last point", "column": "nope_hl", "note": "today"}
    with pytest.raises(AnswerInvalid, match="nope_hl"):
        check(chart_with(highlight=highlight))


def test_extra_field_is_rejected():
    with pytest.raises(AnswerInvalid):
        check(chart_with(colour="red"))


def test_missing_field_is_rejected():
    answer = answer_with()
    del answer["tables_used"]
    with pytest.raises(AnswerInvalid, match="tables_used"):
        check(answer)

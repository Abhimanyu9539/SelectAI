"""The model writes today's date as '{today}', so a saved query's period moves forward each day."""

import pytest

from selectai.agent.prompts import RULES
from selectai.agent.tools import TOOL_DEFINITIONS


def test_rules_say_to_write_today_as_a_placeholder():
    for phrase in (
        "Never write out a date that depends on today",
        "write the placeholder '{today}' instead, braces included",
        "DATE '{today}' - 14",
        "DATE_TRUNC('month', DATE '{today}')",
        "Write a date out only when the user names it",
        "name the period in words",
    ):
        assert phrase in RULES


def test_the_examples_fixed_dates_are_not_to_be_copied():
    assert "use today's dates. The examples were written on another day" in RULES


@pytest.mark.parametrize(
    ("tool", "fields"),
    [("check_sql", ["sql"]), ("run_sql", ["sql"]), ("request_go_ahead", ["sql", "narrower_sql"])],
)
def test_every_sql_input_repeats_the_placeholder(tool, fields):
    [definition] = [t for t in TOOL_DEFINITIONS if t["name"] == tool]
    for field in fields:
        assert "'{today}'" in definition["input_schema"]["properties"][field]["description"]

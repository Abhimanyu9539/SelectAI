"""Once the rows are there, the model answers. It used to run the same SQL again, or check SELECT 1, first."""

from selectai.agent.prompts import RULES


def test_rules_say_to_answer_as_soon_as_the_rows_are_there():
    assert "Never run the same SQL twice" in RULES
    assert "your next reply is the final answer" in RULES


def test_rules_dont_ask_for_a_check_before_every_run():
    # run_sql makes the same checks itself, and a model that skipped check_sql made up for it afterwards.
    assert "Call check_sql before run_sql." not in RULES
    assert "run_sql makes the same checks itself" in RULES

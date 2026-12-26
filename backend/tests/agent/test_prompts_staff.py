"""Staff may not see SQL, so the model is told not to write any for them."""

from datetime import date

from selectai.agent.prompts import build_user_turn

ASK = ("Which mill had the most downtime?", date(2026, 12, 14), 5_000_000)


def test_a_staff_question_says_that_the_user_may_not_see_sql():
    text = build_user_turn(*ASK, role="staff")
    assert "may not see SQL" in text
    assert text.endswith("Question: Which mill had the most downtime?")


def test_an_admin_question_is_unchanged():
    assert build_user_turn(*ASK, role="admin") == build_user_turn(*ASK)
    assert "may not see SQL" not in build_user_turn(*ASK)

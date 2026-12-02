"""The eval runner end to end: test app database, real Redis, PLANT_DB from the small build, a scripted model."""

from datetime import date

import pytest
import redis.asyncio as aioredis

from selectai.agent.loop import ResumeReply
from selectai.appdb.session import session_factory
from selectai.config import get_settings
from selectai.evals.format import EvalCase
from selectai.evals.run import make_env, run_case
from tests.fakes import FakeAnthropic, msg
from tests.fixtures.agent import tool_use
from tests.fixtures.answers import GOOD_ANSWER
from tests.fixtures.api import CLARIFY, answer_with_last_result

pytestmark = pytest.mark.integration

TODAY = date(2026, 12, 20)
REFERENCE = "SELECT mill_code, DATE '{today}' AS today FROM mills"


@pytest.fixture
async def eval_env(db, setup):
    """await eval_env(script): what run_case needs on PLANT_DB, with a FakeAnthropic playing the script."""
    redis = aioredis.Redis.from_url(get_settings().redis_url)

    async def make(script):
        return await make_env(
            session_factory(db.bind),
            get_settings(),
            redis,
            FakeAnthropic(script),
            "plant_db",
            TODAY,
            scan_limit=100_000,
        )

    yield make
    await redis.aclose()


def run_reference_script() -> list:
    """run_sql with the case's reference SQL, then an answer naming the result_id that run_sql returned."""
    return [
        msg(
            tool_use("t1", "run_sql", sql=REFERENCE.format(today=TODAY)),
            stop_reason="tool_use",
        ),
        answer_with_last_result({**GOOD_ANSWER, "chart": None}),
    ]


def result_case(reference_sql: str, **fields) -> EvalCase:
    return EvalCase(
        id="test-001",
        category="aggregation",
        question="Which mills are there?",
        reference_sql=reference_sql,
        **fields,
    )


async def test_a_result_case_passes(eval_env):
    env = await eval_env(run_reference_script())
    r = await run_case(env, result_case(REFERENCE))
    assert (r.passed, r.reason) == (True, "ok")
    assert (r.id, r.category, r.model_calls) == ("test-001", "aggregation", 2)
    assert r.cost_usd > 0


async def test_the_same_answer_fails_against_another_reference(eval_env):
    env = await eval_env(run_reference_script())
    r = await run_case(env, result_case("SELECT name FROM mills"))
    assert (r.passed, r.reason) == (False, "no column matches name")


# Beyond the plan's cases.


async def test_a_clarify_then_the_answer_passes(eval_env):
    env = await eval_env([CLARIFY, *run_reference_script()])
    case = result_case(
        REFERENCE,
        expect_pause="clarify",
        pause_reply=ResumeReply(choice="Slab rejections"),
    )
    r = await run_case(env, case)
    assert (r.passed, r.reason, r.model_calls) == (True, "ok", 3)


async def test_a_pause_only_case_passes_on_the_expected_pause(eval_env):
    env = await eval_env([CLARIFY])
    case = EvalCase(
        id="test-002",
        category="ambiguity",
        question="What is our scrap?",
        expect_pause="clarify",
        grade="pause_only",
    )
    assert (await run_case(env, case)).passed


async def test_an_unexpected_clarify_fails(eval_env):
    env = await eval_env([CLARIFY])
    r = await run_case(env, result_case(REFERENCE))
    assert (r.passed, r.reason) == (False, "unexpected clarify")


async def test_a_missing_pause_fails(eval_env):
    env = await eval_env(run_reference_script())
    case = result_case(
        REFERENCE,
        expect_pause="clarify",
        pause_reply=ResumeReply(choice="Slab rejections"),
    )
    r = await run_case(env, case)
    assert (r.passed, r.reason) == (False, "expected a clarify")


# Phase 2: follow-ups, chart cases and whether pauses were right.


def chart_case(*then: str, chart_type: str = "bar") -> EvalCase:
    return EvalCase(
        id="test-c01",
        category="chart_edit",
        question="Which mills are there?",
        then=list(then),
        grade="chart",
        expect_chart={"type": chart_type},
    )


def chart_answer(chart_type: str):
    chart = {**GOOD_ANSWER["chart"], "type": chart_type, "x": "mill_code", "y": [], "highlight": None}
    return answer_with_last_result({**GOOD_ANSWER, "chart": chart})


async def test_a_chart_case_asks_its_follow_ups_and_grades_the_last_answer(eval_env):
    env = await eval_env([*run_reference_script(), chart_answer("line"), chart_answer("bar")])
    r = await run_case(env, chart_case("Make it a line chart.", "No, bars."))
    assert (r.passed, r.reason, r.pause_ok) == (True, "ok", None)
    assert r.model_calls == 4
    assert r.cost_usd > 0


async def test_a_chart_case_fails_on_the_wrong_type(eval_env):
    env = await eval_env([*run_reference_script(), chart_answer("line")])
    r = await run_case(env, chart_case("Make it a bar chart."))
    assert (r.passed, r.reason) == (False, "chart type line != bar")


async def test_a_follow_up_that_pauses_fails_and_counts_as_a_wrong_pause(eval_env):
    env = await eval_env([*run_reference_script(), CLARIFY])
    r = await run_case(env, chart_case("Make it a bar chart."))
    assert (r.passed, r.reason, r.pause_ok) == (False, "unexpected clarify", False)


async def test_pause_ok_says_if_the_expected_pause_happened(eval_env):
    paused = result_case(REFERENCE, expect_pause="clarify", pause_reply=ResumeReply(choice="Slab rejections"))

    env = await eval_env([CLARIFY, *run_reference_script()])
    assert (await run_case(env, paused)).pause_ok is True

    env = await eval_env(run_reference_script())
    assert (await run_case(env, paused)).pause_ok is False  # it should have asked

    env = await eval_env([CLARIFY])
    assert (await run_case(env, result_case(REFERENCE))).pause_ok is False  # it shouldn't have asked

    env = await eval_env(run_reference_script())
    assert (await run_case(env, result_case(REFERENCE))).pause_ok is None


async def test_today_in_the_models_sql_is_the_evals_today(eval_env):
    script = [
        msg(tool_use("t1", "run_sql", sql=REFERENCE), stop_reason="tool_use"),
        answer_with_last_result({**GOOD_ANSWER, "chart": None}),
    ]
    r = await run_case(await eval_env(script), result_case(REFERENCE))
    assert (r.passed, r.reason) == (True, "ok")

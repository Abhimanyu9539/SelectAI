import json
from datetime import date

import pytest

from selectai.evals.run import CaseResult, default_today, exit_code, summarize


def case(id, category, passed):
    return CaseResult(
        id=id,
        category=category,
        passed=passed,
        reason="ok" if passed else "rows differ",
        duration_s=1.5,
        cost_usd=0.10,
        model_calls=3,
    )


def test_summarize_counts_passes_overall_and_by_category():
    s = summarize(
        [
            case("a", "aggregation", True),
            case("b", "aggregation", False),
            case("c", "ranking", True),
            case("d", "ranking", True),
        ]
    )
    assert (s["total"], s["passed"], s["accuracy"]) == (4, 3, 0.75)
    assert s["by_category"] == {
        "aggregation": {"total": 2, "passed": 1, "accuracy": 0.5},
        "ranking": {"total": 2, "passed": 2, "accuracy": 1.0},
    }
    assert s["total_cost_usd"] == pytest.approx(0.40)
    assert s["avg_cost_usd"] == pytest.approx(0.10)


def test_exit_code_gate():
    assert exit_code(0.80) == 0
    assert exit_code(0.79) == 1


# Beyond the plan's cases.


def test_summarize_of_no_results():
    s = summarize([])
    assert (s["total"], s["passed"], s["accuracy"], s["avg_cost_usd"]) == (
        0,
        0,
        0.0,
        0.0,
    )


def test_default_today_is_the_day_after_the_build(tmp_path):
    path = tmp_path / "build.json"
    path.write_text(
        json.dumps({"profile": "small", "end_date": "2026-12-19"}), encoding="utf-8"
    )
    assert default_today(path) == date(2026, 12, 20)


# Phase 2: latency and pauses.


def timed(duration_s, pause_ok=None):
    return CaseResult("a", "chart_edit", True, "ok", duration_s, 0.10, 3, pause_ok=pause_ok)


def test_summarize_gives_the_median_latency():
    assert summarize([timed(10), timed(1), timed(3)])["median_latency_s"] == 3
    assert summarize([])["median_latency_s"] == 0.0


def test_summarize_counts_only_the_cases_where_a_pause_mattered():
    s = summarize([timed(1, True), timed(1, True), timed(1, False), timed(1, None)])
    assert s["pause_correct"] == {"total": 3, "correct": 2}

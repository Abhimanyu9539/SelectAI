import pytest

from selectai.evals.format import load_cases


def write(tmp_path, cases):
    path = tmp_path / "plant_db.yaml"
    path.write_text("connection_id: plant_db\ncases:\n" + cases, encoding="utf-8")
    return path


def test_a_duplicate_id_raises(tmp_path):
    path = write(
        tmp_path,
        """
  - id: plant-001
    category: aggregation
    question: "How many mills are there?"
    reference_sql: SELECT COUNT(*) FROM mills
  - id: plant-001
    category: aggregation
    question: "How many coils are there?"
    reference_sql: SELECT COUNT(*) FROM coils
""",
    )
    with pytest.raises(ValueError, match="duplicate"):
        load_cases(path)


def test_a_result_case_without_sql_raises(tmp_path):
    path = write(
        tmp_path,
        """
  - id: plant-001
    category: aggregation
    question: "How many mills are there?"
""",
    )
    with pytest.raises(ValueError, match="reference_sql"):
        load_cases(path)


# Beyond the plan's cases.


def test_a_valid_file_loads(tmp_path):
    path = write(
        tmp_path,
        """
  - id: plant-001
    category: aggregation
    question: "Show downtime minutes by mill for the last 7 days."
    reference_sql: SELECT 1 WHERE DATE '{today}' > DATE '2020-01-01'
  - id: plant-002
    category: clarify
    question: "What is our scrap this month?"
    expect_pause: clarify
    grade: pause_only
  - id: plant-003
    category: no_data
    question: "How much downtime did Mill 99 have?"
    grade: no_data
""",
    )
    f = load_cases(path)
    assert f.connection_id == "plant_db"
    assert [c.id for c in f.cases] == ["plant-001", "plant-002", "plant-003"]
    first = f.cases[0]
    assert (
        first.ordered is False
        and first.expect_pause is None
        and first.grade == "result"
    )
    assert "{today}" in first.reference_sql


def test_a_pause_case_without_a_reply_raises(tmp_path):
    path = write(
        tmp_path,
        """
  - id: plant-001
    category: approval
    question: "How many coil events were recorded in the last 30 days?"
    reference_sql: SELECT COUNT(*) FROM coil_events
    expect_pause: approval
""",
    )
    with pytest.raises(ValueError, match="pause_reply"):
        load_cases(path)


def test_a_pause_case_with_a_reply_loads(tmp_path):
    path = write(
        tmp_path,
        """
  - id: plant-001
    category: approval
    question: "How many coil events were recorded in the last 30 days?"
    reference_sql: SELECT COUNT(*) FROM coil_events
    expect_pause: approval
    pause_reply: {decision: run}
""",
    )
    assert load_cases(path).cases[0].pause_reply.decision == "run"


# Phase 2: chart cases.


def test_a_chart_case_loads(tmp_path):
    path = write(
        tmp_path,
        """
  - id: plant-c01
    category: chart_edit
    grade: chart
    question: "Show the total actual output for each of the last 14 days."
    then: ["Make it a bar chart."]
    expect_chart: {type: bar}
""",
    )
    case = load_cases(path).cases[0]
    assert case.then == ["Make it a bar chart."]
    assert (case.expect_chart.type, case.expect_chart.same_result) == ("bar", True)


@pytest.mark.parametrize(
    "present, missing",
    [('then: ["Make it a bar chart."]', "expect_chart"), ("expect_chart: {type: bar}", "then")],
)
def test_a_chart_case_needs_a_follow_up_and_an_expected_chart(tmp_path, present, missing):
    path = write(
        tmp_path,
        f"""
  - id: plant-c01
    category: chart_edit
    grade: chart
    question: "Show the total actual output for each of the last 14 days."
    {present}
""",
    )
    with pytest.raises(ValueError, match=f"plant-c01.*{missing}"):
        load_cases(path)

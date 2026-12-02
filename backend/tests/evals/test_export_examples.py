"""Verified examples exported as a draft of eval cases, and the runner's --no-examples."""

import uuid
from datetime import UTC, date, datetime

import pytest

from selectai.catalog.examples import ExampleRow
from selectai.evals import run
from selectai.evals.export_examples import draft_text
from selectai.evals.format import load_cases

MILLS = "SELECT mill_code, name\nFROM mills\nWHERE commissioned > DATE '2000-01-01'"


def example(id: int, question: str, sql: str) -> ExampleRow:
    return ExampleRow(
        id=id,
        connection_id="plant_db",
        question=question,
        sql=sql,
        tables=["mills"],
        source="manual",
        approved_by=uuid.uuid4(),
        created_at=datetime.now(UTC),
    )


def load(tmp_path, *examples: ExampleRow):
    path = tmp_path / "plant_db-verified-draft.yaml"
    path.write_text(draft_text("plant_db", list(examples)), encoding="utf-8")
    return load_cases(path)


def test_a_draft_loads_as_eval_cases(tmp_path):
    draft = load(tmp_path, example(3, "Which mills: old & new?", MILLS), example(7, "¿Cuántos?", "SELECT 1"))

    assert draft.connection_id == "plant_db"
    assert [(c.id, c.category, c.question, c.reference_sql) for c in draft.cases] == [
        ("plant_db-v3", "verified", "Which mills: old & new?", MILLS),
        ("plant_db-v7", "verified", "¿Cuántos?", "SELECT 1"),
    ]
    assert draft.cases[0].grade == "result"


def test_a_draft_is_easy_to_edit():
    text = draft_text("plant_db", [example(3, "¿Qué molinos?", MILLS)])

    header, body = text.split("\n", 1)
    assert header.startswith("# Draft: replace fixed dates with {today}")
    assert "¿Qué molinos?" in body
    # The SQL is a block with its own lines, as in the other question files.
    assert "  reference_sql: |-\n    SELECT mill_code, name\n    FROM mills\n" in body


def test_braces_in_the_sql_survive_the_runner(tmp_path):
    """The runner fills in {today} with str.format, so any other brace has to be doubled."""
    sql = "SELECT name FROM mills WHERE mill_code ~ '^M[0-9]{1,2}$'"

    [case] = load(tmp_path, example(1, "Which mills?", sql)).cases

    assert case.reference_sql.format(today="2026-12-20") == sql


@pytest.mark.parametrize(("flags", "use_examples"), [([], True), (["--no-examples"], False)])
def test_the_runner_can_leave_the_examples_out(monkeypatch, flags, use_examples):
    calls = []

    async def make_env(*args, **options):
        calls.append(options)

    monkeypatch.setattr(run, "make_env", make_env)
    argv = ["--connection", "plant_db", "--today", str(date(2026, 12, 20)), "--references-only", "--only", "none"]

    with pytest.raises(SystemExit) as stopped:
        run.main([*argv, *flags])

    assert stopped.value.code == 0
    assert calls == [{"use_examples": use_examples}]


def test_today_in_the_sql_is_left_for_the_runner_to_fill_in(tmp_path):
    sql = "SELECT name FROM mills WHERE commissioned < DATE '{today}' AND mill_code ~ '^M[0-9]{1,2}$'"

    [case] = load(tmp_path, example(1, "Which mills?", sql)).cases

    assert case.reference_sql.format(today="2026-12-20") == sql.replace("{today}", "2026-12-20")

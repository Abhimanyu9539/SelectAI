"""Eval case files: each question, its reference SQL, and how its answer is graded."""

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel

from selectai.agent.loop import ResumeReply


class ExpectChart(BaseModel):
    """What a chart change asked in words should give. "table" also accepts an answer without a chart."""

    type: Literal["line", "bar", "area", "table", "kpi"]
    same_result: bool = True


class EvalCase(BaseModel):
    id: str
    question: str
    category: str
    reference_sql: str | None = None  # may contain {today} → 'YYYY-MM-DD'
    ordered: bool = False
    expect_pause: Literal["clarify", "approval"] | None = None
    pause_reply: ResumeReply | None = None
    then: list[str] = []  # follow-up questions, asked in order; only the last answer is graded
    expect_chart: ExpectChart | None = None
    grade: Literal["result", "pause_only", "no_data", "chart"] = "result"


class EvalFile(BaseModel):
    connection_id: Literal["plant_db", "quality_db"]
    cases: list[EvalCase]


def load_cases(path: Path) -> EvalFile:
    """Read a <connection>.yaml file. Raises ValueError for a file that doesn't fit EvalFile or a case that can't run."""
    eval_file = EvalFile.model_validate(
        yaml.safe_load(path.read_text(encoding="utf-8"))
    )
    seen: set[str] = set()
    for case in eval_file.cases:
        if case.id in seen:
            raise ValueError(f"duplicate case id {case.id}")
        seen.add(case.id)
        if case.grade == "result" and not case.reference_sql:
            raise ValueError(f"{case.id}: a result case needs reference_sql")
        if case.expect_pause and not case.pause_reply and case.grade != "pause_only":
            raise ValueError(
                f"{case.id}: a case that expects a pause needs pause_reply"
            )
        if case.grade == "chart" and not (case.expect_chart and case.then):
            missing = "then" if case.expect_chart else "expect_chart"
            raise ValueError(f"{case.id}: a chart case needs {missing}")
    return eval_file

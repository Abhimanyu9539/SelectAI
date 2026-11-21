import { describe, expect, it } from "vitest";

import { effectiveChart, effectiveResultId, isSqlEdited } from "./overrides";
import type { AnswerSpec, ChartSpec } from "./types";

const pick: ChartSpec = {
  type: "line",
  title: "Daily output",
  x: "prod_date",
  y: [{ column: "actual_tonnes", label: "Actual", style: "solid" }],
  split_by: null,
  y_unit: "t",
  highlight: null,
  reason: "line, because the x-axis is a date",
};
const saved: ChartSpec = { ...pick, type: "bar" };
const answer: AnswerSpec = {
  title: "Daily output",
  answer: "Mill 3 made 41,820 tonnes.",
  result_id: "r1",
  chart: pick,
  follow_ups: [],
  tables_used: ["daily_production"],
};

describe("effectiveChart", () => {
  it("is the saved chart when there is one", () => {
    expect(effectiveChart(answer, { chart: saved })).toEqual(saved);
    expect(effectiveChart({ ...answer, chart: null }, { chart: saved })).toEqual(saved);
  });

  it("is Select AI's pick otherwise", () => {
    expect(effectiveChart(answer)).toEqual(pick);
    expect(effectiveChart(answer, {})).toEqual(pick);
    expect(effectiveChart(answer, { result_id: "r2" })).toEqual(pick);
  });

  it("is null without an answer, or for an answer without a chart", () => {
    expect(effectiveChart(undefined)).toBeNull();
    expect(effectiveChart({ ...answer, chart: null })).toBeNull();
  });
});

describe("effectiveResultId", () => {
  it("prefers the edited query's result, and falls back to the answer's", () => {
    expect(effectiveResultId(answer, { result_id: "r2" })).toBe("r2");
    expect(effectiveResultId(answer, { chart: saved })).toBe("r1");
    expect(effectiveResultId(answer)).toBe("r1");
  });

  it("is null when there is no result", () => {
    expect(effectiveResultId(undefined)).toBeNull();
    expect(effectiveResultId({ ...answer, result_id: null })).toBeNull();
  });
});

describe("isSqlEdited", () => {
  it("is true only when the turn's SQL was edited", () => {
    expect(isSqlEdited({ sql_edited: true })).toBe(true);
    expect(isSqlEdited({ chart: saved })).toBe(false);
    expect(isSqlEdited(undefined)).toBe(false);
  });
});

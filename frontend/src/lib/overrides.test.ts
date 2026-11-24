import { describe, expect, it } from "vitest";

import { chartFor, effectiveChart, effectiveResultId, isSqlEdited } from "./overrides";
import type { AnswerSpec, ChartSpec, ResultColumn } from "./types";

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

describe("chartFor", () => {
  const highlight = { rule: "lowest y" as const, column: "actual_tonnes", note: "6 Dec · Mill 3 roll change" };
  const marked: AnswerSpec = { ...answer, chart: { ...pick, highlight } };
  const columns: ResultColumn[] = [
    { name: "prod_date", type: "date" },
    { name: "actual_tonnes", type: "number" },
  ];
  const others: ResultColumn[] = [
    { name: "mill_code", type: "text" },
    { name: "mill_id", type: "number" },
  ];

  it("is the effective chart while the SQL is Select AI's", () => {
    expect(chartFor(marked, undefined, columns)).toEqual(marked.chart);
    expect(chartFor(marked, { chart: saved }, columns)).toEqual(saved);
    expect(chartFor({ ...answer, chart: null }, undefined, columns)).toBeNull();
  });

  it("drops Select AI's highlight after an SQL edit, as its note is about the other result", () => {
    expect(chartFor(marked, { sql_edited: true }, columns)).toEqual(pick);
  });

  it("keeps the highlight of a chart the user saved", () => {
    const own = { ...saved, highlight };
    expect(chartFor(marked, { chart: own, sql_edited: true }, columns)).toEqual(own);
  });

  it("is a first chart when the edited query has other columns", () => {
    expect(chartFor(marked, { sql_edited: true }, others)).toMatchObject({ type: "bar", x: "mill_code", highlight: null });
    expect(chartFor(marked, { sql_edited: true }, [others[0]])).toBeNull();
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

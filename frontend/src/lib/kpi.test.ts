import { describe, expect, it } from "vitest";

import { formatKpi, kpiParts } from "./kpi";
import type { ChartSpec, QueryResult } from "./types";

const spec: ChartSpec = {
  type: "kpi",
  title: "Output, last 14 days",
  x: "vs_plan",
  y: [{ column: "output_t", label: "Output", style: "solid" }],
  split_by: null,
  y_unit: "t",
  highlight: null,
  reason: "kpi, because it's a single number",
};
const result: QueryResult = {
  result_id: "r1",
  columns: [
    { name: "output_t", type: "number" },
    { name: "vs_plan", type: "text" },
  ],
  rows: [[57120, "97.1% of plan · 1,680 t short"]],
  truncated: false,
};

describe("formatKpi", () => {
  it.each([
    [57120, "t", "57,120 t"],
    [26.4, "h", "26.4 h"],
    [6, "of 14", "6 of 14"],
    [3820.46, null, "3,820.5"],
    [0, "t", "0 t"],
  ])("writes %s with unit %s as %s", (value, unit, expected) => {
    expect(formatKpi(value, unit)).toBe(expected);
  });

  it("keeps two digits of a number below 1, so a small rate isn't shown as 0", () => {
    expect(formatKpi(0.04, "%")).toBe("0.04 %");
    expect(formatKpi(0.0346, null)).toBe("0.035");
    expect(formatKpi(-0.04, null)).toBe("-0.04");
  });

  it("writes a dash for no value, without the unit", () => {
    expect(formatKpi(null, "t")).toBe("—");
    expect(formatKpi(undefined, "t")).toBe("—");
  });

  it("writes anything else as it is", () => {
    expect(formatKpi("Mill 3", null)).toBe("Mill 3");
  });
});

describe("kpiParts", () => {
  it("gives the title, the number with its unit, and the comparison", () => {
    expect(kpiParts(spec, result)).toEqual({
      label: "Output, last 14 days",
      value: "57,120 t",
      comparison: "97.1% of plan · 1,680 t short",
    });
  });

  it("finds the columns by name, in any order", () => {
    const swapped = { ...result, columns: [...result.columns].reverse(), rows: [["On plan", 57120]] };

    expect(kpiParts(spec, swapped)).toMatchObject({ value: "57,120 t", comparison: "On plan" });
  });

  it("shows a dash and no comparison without rows", () => {
    expect(kpiParts(spec, { ...result, rows: [] })).toMatchObject({ value: "—", comparison: null });
  });

  it.each([
    ["the chart names none", { ...spec, x: null }, result],
    ["it is NULL", spec, { ...result, rows: [[57120, null]] }],
    ["its column is gone", { ...spec, x: "vs_last_week" }, result],
  ])("has no comparison when %s", (_, s, r) => {
    expect(kpiParts(s, r)).toMatchObject({ value: "57,120 t", comparison: null });
  });
});

import { describe, expect, it } from "vitest";

import { applyChange, chartOrDefault, defaultSpecFor, specProblems } from "./chartSettings";
import type { ChartSpec, ResultColumn } from "./types";

const columns: ResultColumn[] = [
  { name: "prod_date", type: "date" },
  { name: "mill", type: "text" },
  { name: "actual_tonnes", type: "number" },
  { name: "planned_tonnes", type: "number" },
];

const line: ChartSpec = {
  type: "line",
  title: "Daily output vs plan",
  x: "prod_date",
  y: [
    { column: "actual_tonnes", label: "Actual", style: "solid" },
    { column: "planned_tonnes", label: "Plan", style: "dashed" },
  ],
  split_by: null,
  y_unit: "t",
  highlight: null,
  reason: "line, because the x-axis is a date",
};

describe("applyChange", () => {
  it("keeps the label and style of the y columns that stay, and gives a new one its own name", () => {
    const planOnly = applyChange(line, { kind: "y", columns: ["planned_tonnes"] });
    expect(planOnly.y).toEqual([{ column: "planned_tonnes", label: "Plan", style: "dashed" }]);

    const both = applyChange(planOnly, { kind: "y", columns: ["actual_tonnes", "planned_tonnes"] });
    expect(both.y).toEqual([
      { column: "actual_tonnes", label: "actual_tonnes", style: "solid" },
      { column: "planned_tonnes", label: "Plan", style: "dashed" },
    ]);
  });

  it("changes only the type, so x and y stay", () => {
    expect(applyChange(line, { kind: "type", value: "area" })).toEqual({ ...line, type: "area" });
  });

  it("changes one series' label or style and leaves the rest of it", () => {
    const renamed = applyChange(line, { kind: "series", column: "planned_tonnes", label: "Target" });
    expect(renamed.y[1]).toEqual({ column: "planned_tonnes", label: "Target", style: "dashed" });
    expect(renamed.y[0]).toEqual(line.y[0]);

    const solid = applyChange(line, { kind: "series", column: "planned_tonnes", style: "solid" });
    expect(solid.y[1]).toEqual({ column: "planned_tonnes", label: "Plan", style: "solid" });
  });

  it("sets x, split, title, unit and highlight", () => {
    const highlight = { rule: "lowest y" as const, column: "actual_tonnes", note: "Roll change" };

    expect(applyChange(line, { kind: "x", value: "mill" })).toEqual({ ...line, x: "mill" });
    expect(applyChange(line, { kind: "split", value: "mill" })).toEqual({ ...line, split_by: "mill" });
    expect(applyChange(line, { kind: "title", value: "Output" })).toEqual({ ...line, title: "Output" });
    expect(applyChange(line, { kind: "unit", value: null })).toEqual({ ...line, y_unit: null });
    expect(applyChange(line, { kind: "highlight", value: highlight })).toEqual({ ...line, highlight });
  });

  it("never changes the spec it is given", () => {
    const before = structuredClone(line);
    applyChange(line, { kind: "series", column: "actual_tonnes", label: "Made" });
    applyChange(line, { kind: "y", columns: [] });

    expect(line).toEqual(before);
  });
});

describe("specProblems", () => {
  it("is empty for a chart that fits", () => {
    expect(specProblems(line, columns)).toEqual([]);
  });

  it("names each missing column once, wherever the chart uses it", () => {
    const spec: ChartSpec = {
      ...line,
      x: "day",
      y: [{ column: "tonnes", label: "Tonnes", style: "solid" }],
      split_by: "plant",
      highlight: { rule: "lowest y", column: "tonnes", note: "" },
    };

    expect(specProblems(spec, columns)).toEqual([
      "Column 'day' isn't in this result.",
      "Column 'tonnes' isn't in this result.",
      "Column 'plant' isn't in this result.",
    ]);
  });

  it.each(["line", "bar", "area"] as const)("asks a %s chart for an x and a y", (type) => {
    expect(specProblems({ ...line, type, x: null }, columns)).toEqual(["Pick a column for the X axis."]);
    expect(specProblems({ ...line, type, y: [] }, columns)).toEqual(["Pick a column for the Y axis."]);
  });

  it("asks a kpi for its number, but not for an x", () => {
    expect(specProblems({ ...line, type: "kpi", x: null }, columns)).toEqual([]);
    expect(specProblems({ ...line, type: "kpi", x: null, y: [] }, columns)).toEqual(["Pick the number to show."]);
  });

  it("refuses a y column that isn't a number", () => {
    const spec = applyChange(line, { kind: "y", columns: ["actual_tonnes", "mill"] });

    expect(specProblems(spec, columns)).toEqual(["Column 'mill' isn't a number, so it can't be plotted."]);
  });

  it("lets a table have no axes and text columns, since it draws nothing", () => {
    expect(specProblems({ ...line, type: "table", x: null, y: [] }, columns)).toEqual([]);
    expect(specProblems(applyChange({ ...line, type: "table" }, { kind: "y", columns: ["mill"] }), columns)).toEqual([]);
  });
});

describe("chartOrDefault", () => {
  it("keeps a chart that fits the result", () => {
    expect(chartOrDefault(line, columns)).toBe(line);
  });

  it("falls back to a default one without a chart, or when a column is gone", () => {
    expect(chartOrDefault(null, columns)).toEqual(defaultSpecFor(columns));
    expect(chartOrDefault({ ...line, x: "gone" }, columns)).toEqual(defaultSpecFor(columns));
  });
});

describe("defaultSpecFor", () => {
  it("is a line of the first number over the first date", () => {
    const spec = defaultSpecFor([columns[1], columns[0], columns[2], columns[3]]);

    expect(spec).toMatchObject({
      type: "line",
      x: "prod_date",
      y: [{ column: "actual_tonnes", label: "actual_tonnes", style: "solid" }],
      split_by: null,
      highlight: null,
    });
    expect(specProblems(spec!, columns)).toEqual([]);
  });

  it("is a line over a datetime too", () => {
    const events: ResultColumn[] = [{ name: "event_time", type: "datetime" }, columns[2]];

    expect(defaultSpecFor(events)).toMatchObject({ type: "line", x: "event_time" });
  });

  it("is bars over the first text column when there is no date", () => {
    expect(defaultSpecFor([columns[2], columns[1]])).toMatchObject({ type: "bar", x: "mill" });
  });

  it("is null when no column is a number", () => {
    expect(defaultSpecFor([columns[0], columns[1]])).toBeNull();
  });
});

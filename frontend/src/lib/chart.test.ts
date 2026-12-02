import { describe, expect, it } from "vitest";

import { chartSpecToOption, kpiShowsWholeResult } from "./chart";
import type { ChartSpec, QueryResult } from "./types";

// The parts of the option these tests read.
type Built = {
  title: { text: string };
  tooltip: { trigger: string };
  legend: { show: boolean };
  xAxis: { type: string };
  yAxis: { name: string | null };
  series: {
    type: string;
    name: string;
    data: [unknown, unknown][];
    lineStyle?: { type: string };
    areaStyle?: object;
    markPoint?: { data: { coord: [unknown, unknown] }[]; label: { formatter: string } };
  }[];
};

const build = (spec: ChartSpec, result: QueryResult) => chartSpecToOption(spec, result) as unknown as Built;

// 14 days of output against plan; the dip is on 6 Dec.
const OUTPUT = [4120, 4310, 3980, 4250, 4170, 4290, 4240, 2950, 3610, 4330, 4210, 3890, 4360, 4400];
const daily: QueryResult = {
  result_id: "r1",
  columns: [
    { name: "production_date", type: "date" },
    { name: "output_t", type: "number" },
    { name: "plan_t", type: "number" },
  ],
  rows: OUTPUT.map((output, i) => [`2026-${i < 2 ? "11" : "12"}-${String(i < 2 ? 29 + i : i - 1).padStart(2, "0")}`, output, 4200]),
  truncated: false,
};

// Two days for each of four mills.
const byMill: QueryResult = {
  result_id: "r2",
  columns: [
    { name: "day", type: "date" },
    { name: "mill", type: "text" },
    { name: "output_t", type: "number" },
    { name: "plan_t", type: "number" },
  ],
  rows: [
    ["2026-12-01", "Mill 3", 900, 1000],
    ["2026-12-01", "Mill 1", 1100, 1000],
    ["2026-12-01", "Mill 2", 1250, 1000],
    ["2026-12-01", "Mill 4", 980, 1000],
    ["2026-12-02", "Mill 3", 940, 1000],
    ["2026-12-02", "Mill 1", 1050, 1000],
    ["2026-12-02", "Mill 2", 1190, 1000],
    ["2026-12-02", "Mill 4", 1010, 1000],
  ],
  truncated: false,
};

function spec(overrides: Partial<ChartSpec>): ChartSpec {
  return {
    type: "line",
    title: "Daily output vs plan, tonnes",
    x: "production_date",
    y: [{ column: "output_t", label: "Actual", style: "solid" }],
    split_by: null,
    y_unit: "t",
    highlight: null,
    reason: "line, because the x-axis is a date",
    ...overrides,
  };
}

const actualAndPlan = [
  { column: "output_t", label: "Actual", style: "solid" as const },
  { column: "plan_t", label: "Plan", style: "dashed" as const },
];

describe("chartSpecToOption", () => {
  it("draws a line over dates on a time axis, one point per row", () => {
    const option = build(spec({}), daily);

    expect(option.xAxis.type).toBe("time");
    expect(option.series).toHaveLength(1);
    expect(option.series[0].type).toBe("line");
    expect(option.series[0].name).toBe("Actual");
    expect(option.series[0].data).toHaveLength(14);
    expect(option.series[0].data[0]).toEqual(["2026-11-29", 4120]);
  });

  it("draws bars over text on a category axis", () => {
    const option = build(spec({ type: "bar", x: "mill", title: "Output by mill" }), byMill);

    expect(option.xAxis.type).toBe("category");
    expect(option.series[0].type).toBe("bar");
  });

  it("splits into one series per value, in the order the values first appear", () => {
    const option = build(spec({ x: "day", split_by: "mill" }), byMill);

    expect(option.series.map((s) => s.name)).toEqual(["Mill 3", "Mill 1", "Mill 2", "Mill 4"]);
    expect(option.series[0].data).toEqual([
      ["2026-12-01", 900],
      ["2026-12-02", 940],
    ]);
  });

  it("names split series 'label · value' when there is more than one y", () => {
    const option = build(spec({ x: "day", split_by: "mill", y: actualAndPlan }), byMill);

    expect(option.series).toHaveLength(8);
    expect(option.series.slice(0, 2).map((s) => s.name)).toEqual(["Actual · Mill 3", "Plan · Mill 3"]);
  });

  it("marks the lowest y with the note, on the series that holds it", () => {
    const note = "6 Dec · Mill 3 roll change";
    const option = build(
      spec({ y: actualAndPlan, highlight: { rule: "lowest y", column: "output_t", note } }),
      daily,
    );

    const [actual, plan] = option.series;
    expect(actual.markPoint?.data[0].coord).toEqual(["2026-12-06", 2950]);
    expect(actual.markPoint?.label.formatter).toBe(note);
    expect(plan.markPoint).toBeUndefined();
  });

  it("marks the highest y on the split series it belongs to", () => {
    const option = build(
      spec({ x: "day", split_by: "mill", highlight: { rule: "highest y", column: "output_t", note: "Best day" } }),
      byMill,
    );

    const marked = option.series.filter((s) => s.markPoint);
    expect(marked.map((s) => s.name)).toEqual(["Mill 2"]);
    expect(marked[0].markPoint?.data[0].coord).toEqual(["2026-12-01", 1250]);
  });

  it("marks the last point as the row with the largest x, wherever it sits in the result", () => {
    const shuffled = { ...daily, rows: [daily.rows[13], ...daily.rows.slice(0, 13)] };
    const option = build(spec({ highlight: { rule: "last point", column: "output_t", note: "Latest" } }), shuffled);

    expect(option.series[0].markPoint?.data[0].coord).toEqual(["2026-12-12", 4400]);
  });

  it("draws a dashed series with a dashed line", () => {
    const option = build(spec({ y: actualAndPlan }), daily);

    expect(option.series.map((s) => s.lineStyle?.type)).toEqual(["solid", "dashed"]);
  });

  it("draws an area as a line with an area fill", () => {
    const option = build(spec({ type: "area" }), daily);

    expect(option.series[0].type).toBe("line");
    expect(option.series[0].areaStyle).toBeDefined();
  });

  it("names the y axis by its unit, titles the chart and uses an axis tooltip", () => {
    const option = build(spec({}), daily);

    expect(option.yAxis.name).toBe("t");
    expect(option.title.text).toBe("Daily output vs plan, tonnes");
    expect(option.tooltip.trigger).toBe("axis");
  });

  it("shows the legend only when there is more than one series", () => {
    expect(build(spec({}), daily).legend.show).toBe(false);
    expect(build(spec({ y: actualAndPlan }), daily).legend.show).toBe(true);
  });

  it("keeps a long legend on one line, as there is room for one above the chart", () => {
    const { legend } = chartSpecToOption(spec({ y: actualAndPlan }), daily) as { legend: { type?: string } };
    expect(legend.type).toBe("scroll");
  });

  it("gives the title's room to the chart when there is no title", () => {
    const tops = (title: string, y: ChartSpec["y"]) => {
      const { legend, grid } = chartSpecToOption(spec({ title, y }), daily) as { legend: { top: number }; grid: { top: number } };
      return { legend: legend.top, grid: grid.top };
    };
    const one = [actualAndPlan[0]];

    expect(tops("Output", actualAndPlan)).toEqual({ legend: 24, grid: 74 });
    expect(tops("", actualAndPlan)).toEqual({ legend: 0, grid: 50 });
    expect(tops("Output", one).grid).toBe(52);
    expect(tops("", one).grid).toBe(28);
  });

  it("returns null for a kpi or a table, which aren't drawn as charts", () => {
    expect(chartSpecToOption(spec({ type: "kpi", x: null }), daily)).toBeNull();
    expect(chartSpecToOption(spec({ type: "table" }), daily)).toBeNull();
  });
});

// Fits a phone: a long note or a crowded axis must not run past the chart's edge.
describe("chartSpecToOption on a narrow chart", () => {
  type Narrow = {
    xAxis: { axisLabel: { hideOverlap: boolean } };
    series: { markPoint?: { label: { align: string; width: number; overflow: string } } }[];
  };
  const read = (s: ChartSpec, result: QueryResult) => chartSpecToOption(s, result) as unknown as Narrow;
  const noteAt = (s: ChartSpec, result: QueryResult) => read(s, result).series.find((x) => x.markPoint)?.markPoint?.label;
  const lowest = { rule: "lowest y" as const, column: "output_t", note: "A long note about the day output fell" };
  // Daily rows with the lowest output moved to row i.
  const lowAt = (i: number) => ({ ...daily, rows: daily.rows.map((r, j) => (j === i ? [r[0], 100, r[2]] : r)) });

  it("wraps the note", () => {
    const label = noteAt(spec({ highlight: lowest }), daily);

    expect(label?.overflow).toBe("break");
    expect(label?.width).toBeGreaterThan(0);
  });

  it("runs the note toward the middle: left near the start, centred in the middle, right near the end", () => {
    expect(noteAt(spec({ highlight: lowest }), lowAt(0))?.align).toBe("left");
    expect(noteAt(spec({ highlight: lowest }), daily)?.align).toBe("center");
    expect(noteAt(spec({ highlight: lowest }), lowAt(12))?.align).toBe("right");
  });

  it("places a date by its value, wherever its row sits in the result", () => {
    const low = lowAt(12);
    const shuffled = { ...low, rows: [low.rows[12], ...low.rows.filter((_, j) => j !== 12)] };

    expect(noteAt(spec({ highlight: lowest }), shuffled)?.align).toBe("right");
  });

  it("places a category in the order it first appears, as the axis draws it", () => {
    // Mill 3 is the lowest and comes first, though "Mill 3" sorts third.
    expect(noteAt(spec({ type: "bar", x: "mill", highlight: lowest }), byMill)?.align).toBe("left");
  });

  it("drops x-axis labels that would overlap", () => {
    expect(read(spec({}), daily).xAxis.axisLabel.hideOverlap).toBe(true);
    expect(read(spec({ type: "bar", x: "mill" }), byMill).xAxis.axisLabel.hideOverlap).toBe(true);
  });
});

describe("kpiShowsWholeResult", () => {
  const kpi = spec({ type: "kpi", x: null, y: [{ column: "event_count", label: "Coil events", style: "solid" }], y_unit: null });
  const oneCell: QueryResult = {
    result_id: "r3",
    columns: [{ name: "event_count", type: "number" }],
    rows: [[35151]],
    truncated: false,
  };

  it("is true when the big number is the result's only value", () => {
    expect(kpiShowsWholeResult(kpi, oneCell)).toBe(true);
  });

  it("is false when the row has more columns than the big number", () => {
    const withRange: QueryResult = {
      ...oneCell,
      columns: [...oneCell.columns, { name: "from_date", type: "date" }],
      rows: [[35151, "2026-11-20"]],
    };
    expect(kpiShowsWholeResult(kpi, withRange)).toBe(false);
  });

  it("is true when the row holds only the number and the comparison under it", () => {
    const withComparison: QueryResult = {
      ...oneCell,
      columns: [...oneCell.columns, { name: "vs_last_week", type: "text" }],
      rows: [[35151, "4% more than last week"]],
    };
    expect(kpiShowsWholeResult({ ...kpi, x: "vs_last_week" }, withComparison)).toBe(true);
    expect(kpiShowsWholeResult({ ...kpi, x: "vs_last_week", y: [] }, withComparison)).toBe(false);
  });

  it("is false when there is more than one row", () => {
    expect(kpiShowsWholeResult(kpi, { ...oneCell, rows: [[35151], [120]] })).toBe(false);
  });

  it("is false for another chart, or none", () => {
    expect(kpiShowsWholeResult(spec({ type: "table", x: null, y: kpi.y }), oneCell)).toBe(false);
    expect(kpiShowsWholeResult(null, oneCell)).toBe(false);
  });

  it("is false when the big number reads a column the result doesn't have", () => {
    const other = spec({ type: "kpi", x: null, y: [{ column: "total", label: "Total", style: "solid" }] });
    expect(kpiShowsWholeResult(other, oneCell)).toBe(false);
  });
});

describe("chartSpecToOption with a spec that doesn't fit the result", () => {
  it.each([
    ["no x", { x: null }],
    ["no y", { y: [] }],
    ["a missing column", { split_by: "mill" }],
    ["a y that isn't a number", { y: [{ column: "production_date", label: "Day", style: "solid" as const }] }],
  ])("returns null for %s", (_, change) => {
    expect(chartSpecToOption(spec(change), daily)).toBeNull();
  });
});

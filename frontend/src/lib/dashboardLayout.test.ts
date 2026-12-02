import { describe, expect, it } from "vitest";

import {
  anyRefreshing,
  chartTypeLabel,
  fromGridLayout,
  inReadingOrder,
  refreshedLabel,
  sourceLabel,
  toGridLayout,
} from "./dashboardLayout";
import type { ChartSpec, ReportView } from "./types";

function report(id: string, fields: Partial<ReportView> = {}): ReportView {
  return {
    id,
    name: "Output",
    chart_spec: null,
    saved_chart_spec: null,
    grid: { x: 0, y: 0, w: 6, h: 6 },
    refresh_mode: "with_dashboard",
    status: "ok",
    status_detail: null,
    last_result_id: "r1",
    last_refreshed_at: null,
    insight: null,
    source_question: "How much did we make?",
    comment_count: 0,
    ...fields,
  } as ReportView;
}

const tile = report("a", { grid: { x: 3, y: 0, w: 3, h: 2 } });
const chart = report("b", { grid: { x: 0, y: 2, w: 8, h: 6 } });

describe("the grid layout", () => {
  it("places each report by its id", () => {
    expect(toGridLayout([tile, chart])).toEqual([
      { i: "a", x: 3, y: 0, w: 3, h: 2 },
      { i: "b", x: 0, y: 2, w: 8, h: 6 },
    ]);
  });

  it("goes back to the same positions, without what the grid adds", () => {
    const layout = toGridLayout([tile, chart]).map((item) => ({ ...item, moved: false, static: false }));
    expect(fromGridLayout(layout)).toEqual([
      { report_id: "a", x: 3, y: 0, w: 3, h: 2 },
      { report_id: "b", x: 0, y: 2, w: 8, h: 6 },
    ]);
  });

  it("keeps the edited positions when a report came or went in the meantime", () => {
    const edited = [
      { i: "a", x: 0, y: 6, w: 4, h: 3 },
      { i: "removed", x: 0, y: 0, w: 6, h: 6 },
    ];
    expect(toGridLayout([tile, chart], edited)).toEqual([
      { i: "a", x: 0, y: 6, w: 4, h: 3 },
      { i: "b", x: 0, y: 2, w: 8, h: 6 },
    ]);
  });

  it("reads from the top, and from the left within a row", () => {
    const left = report("c", { grid: { x: 0, y: 0, w: 3, h: 2 } });
    const reports = [chart, tile, left];
    expect(inReadingOrder(reports).map((r) => r.id)).toEqual(["c", "a", "b"]);
    expect(reports).toEqual([chart, tile, left]);
  });
});

describe("anyRefreshing", () => {
  it("is true while one is new or refreshing", () => {
    expect(anyRefreshing([report("a"), report("b", { status: "refreshing" })])).toBe(true);
    expect(anyRefreshing([report("a", { status: "new" })])).toBe(true);
  });

  it("is false when all are done, however they ended", () => {
    const failed = report("b", { status: "failed", status_detail: { reason: "The query timed out." } });
    expect(anyRefreshing([report("a"), failed, report("c", { status: "needs_approval" })])).toBe(false);
    expect(anyRefreshing([])).toBe(false);
  });
});

describe("refreshedLabel", () => {
  const now = new Date(2026, 11, 14, 15, 0);
  it.each([
    [new Date(2026, 11, 14, 11, 32), "today 11:32"],
    [new Date(2026, 11, 14, 0, 5), "today 00:05"],
    [new Date(2026, 11, 13, 8, 0), "yesterday 08:00"],
    [new Date(2026, 11, 10, 8, 0), "10 Dec 08:00"],
    [new Date(2026, 8, 3, 8, 0), "3 Sep 08:00"],
  ])("says %s as %s", (at, label) => {
    expect(refreshedLabel(at.toISOString(), now)).toBe(label);
  });

  it("knows yesterday across a month's end", () => {
    expect(refreshedLabel(new Date(2026, 10, 30, 23, 59).toISOString(), new Date(2026, 11, 1, 0, 1))).toBe("yesterday 23:59");
  });

  it("says never without a refresh", () => {
    expect(refreshedLabel(null, now)).toBe("never");
  });
});

describe("chartTypeLabel", () => {
  it.each([
    ["line", "Line chart"],
    ["bar", "Bar chart"],
    ["area", "Area chart"],
    ["table", "Table"],
    ["kpi", "KPI"],
  ] as const)("calls %s a %s", (type, label) => {
    expect(chartTypeLabel({ type } as ChartSpec)).toBe(label);
  });

  it("calls a report without a chart a table", () => {
    expect(chartTypeLabel(null)).toBe("Table");
  });
});

describe("sourceLabel", () => {
  it("quotes the question, cut after 40 characters", () => {
    expect(sourceLabel("Which mill had the most downtime?")).toBe("from “Which mill had the most downtime?”");
    expect(sourceLabel("Plot daily output against plan for the last 14 days")).toBe(
      "from “Plot daily output against plan for the l…”",
    );
  });
});

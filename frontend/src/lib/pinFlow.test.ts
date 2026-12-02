import { describe, expect, it } from "vitest";

import { defaultReportName, pinIntent, readyToPin } from "./pinFlow";
import type { ChartSpec } from "./types";

const intentOf = (search: string) => pinIntent(new URLSearchParams(search));

describe("pinIntent", () => {
  it("pins to the dashboard in pinTo", () => {
    expect(intentOf("?pinTo=d1")).toEqual({ kind: "pin", dashboardId: "d1" });
  });

  it("replaces the report in replaceReport on its dashboard", () => {
    expect(intentOf("?replaceReport=r1&dashboard=d1")).toEqual({ kind: "replace", dashboardId: "d1", reportId: "r1" });
  });

  it.each(["", "?tab=sql", "?dashboard=d1", "?replaceReport=r1", "?pinTo="])("wants nothing for %j", (search) => {
    expect(intentOf(search)).toBeNull();
  });
});

describe("readyToPin", () => {
  it.each(["running", "awaiting_clarification", "awaiting_approval"] as const)("waits while the turn is %s", (status) => {
    expect(readyToPin({ status })).toBe("wait");
  });

  it("pins an answer with a result", () => {
    expect(readyToPin({ status: "answered", answer: { result_id: "r1" } })).toBe("pin");
  });

  it("has nothing to pin when the answer has no result", () => {
    expect(readyToPin({ status: "answered", answer: { result_id: null } })).toBe("no_result");
  });

  it("says when the turn failed", () => {
    expect(readyToPin({ status: "failed" })).toBe("failed");
  });
});

describe("defaultReportName", () => {
  const chart: ChartSpec = {
    type: "bar",
    title: "Downtime by mill",
    x: "mill",
    y: [],
    split_by: null,
    y_unit: "h",
    highlight: null,
    reason: "",
  };

  it("is the chart's title", () => {
    expect(defaultReportName(chart, "Which mill stopped the most?")).toBe("Downtime by mill");
  });

  it.each([null, { ...chart, title: "  " }])("is the question when the chart has no title", (untitled) => {
    expect(defaultReportName(untitled, "Which mill stopped the most?")).toBe("Which mill stopped the most?");
  });

  it("is at most as long as the API takes", () => {
    expect(defaultReportName(null, "x".repeat(200))).toHaveLength(80);
  });
});

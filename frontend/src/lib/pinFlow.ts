// What the answer page does with an answer that was asked for on a dashboard.

import type { ChartSpec, ConversationStatus } from "./types";

/** Why the answer page was opened from a dashboard: for a new report, or for another answer in one it has. */
export type PinIntent =
  | { kind: "pin"; dashboardId: string }
  | { kind: "replace"; dashboardId: string; reportId: string };

/** The longest report name the API takes. */
export const MAX_REPORT_NAME = 80;

/** Reads ?pinTo=, or ?replaceReport= with ?dashboard=. null when the page wasn't opened from a dashboard. */
export function pinIntent(params: URLSearchParams): PinIntent | null {
  const pinTo = params.get("pinTo");
  const reportId = params.get("replaceReport");
  const dashboardId = params.get("dashboard");
  if (pinTo) {
    return { kind: "pin", dashboardId: pinTo };
  }
  return reportId && dashboardId ? { kind: "replace", dashboardId, reportId } : null;
}

/** Whether the turn's answer can go on the dashboard now, later or not at all. */
export function readyToPin(turn: {
  status: ConversationStatus;
  answer?: { result_id: string | null };
}): "wait" | "pin" | "no_result" | "failed" {
  if (turn.status === "failed") {
    return "failed";
  }
  if (turn.status !== "answered") {
    return "wait";
  }
  return turn.answer?.result_id ? "pin" : "no_result";
}

/** The name a report starts with, as the API picks it too. */
export function defaultReportName(chart: ChartSpec | null, question: string): string {
  return (chart?.title.trim() || question).slice(0, MAX_REPORT_NAME);
}

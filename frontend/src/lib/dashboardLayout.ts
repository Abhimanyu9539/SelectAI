// Where a dashboard's reports sit on its grid, and the short texts on their cards.

import type { ChartSpec, ReportView } from "./types";

type GridItem = { i: string; x: number; y: number; w: number; h: number };

const TYPE_LABELS: Record<ChartSpec["type"], string> = {
  line: "Line chart",
  bar: "Bar chart",
  area: "Area chart",
  table: "Table",
  kpi: "KPI",
};
const MAX_SOURCE = 40;

/** The reports as react-grid-layout places them, by report id. One that is in `edited` is where that puts it. */
export function toGridLayout(reports: ReportView[], edited: readonly GridItem[] = []): GridItem[] {
  return reports.map(({ id, grid: { x, y, w, h } }) => edited.find((item) => item.i === id) ?? { i: id, x, y, w, h });
}

/** The grid's layout as PUT /api/dashboards/{id}/layout takes it. */
export function fromGridLayout(layout: readonly GridItem[]) {
  return layout.map(({ i, x, y, w, h }) => ({ report_id: i, x, y, w, h }));
}

/** From the top down, and from the left within a row. */
export function inReadingOrder(reports: ReportView[]): ReportView[] {
  return reports.toSorted((a, b) => a.grid.y - b.grid.y || a.grid.x - b.grid.x);
}

export function isRefreshing(report: ReportView): boolean {
  return report.status === "new" || report.status === "refreshing";
}

export function anyRefreshing(reports: ReportView[]): boolean {
  return reports.some(isRefreshing);
}

/** When that was, in the reader's time zone: "today 11:32", "yesterday 08:00", "10 Dec 08:00" or "never". */
export function refreshedLabel(at: string | null, now: Date): string {
  if (at === null) {
    return "never";
  }
  const date = new Date(at);
  const time = date.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  const yesterday = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1);
  if (date.toDateString() === now.toDateString()) {
    return `today ${time}`;
  }
  if (date.toDateString() === yesterday.toDateString()) {
    return `yesterday ${time}`;
  }
  return `${date.getDate()} ${date.toLocaleDateString("en-US", { month: "short" })} ${time}`;
}

export function chartTypeLabel(spec: ChartSpec | null): string {
  return TYPE_LABELS[spec?.type ?? "table"];
}

/** The question a report came from, short enough for its card. */
export function sourceLabel(question: string): string {
  const short = question.length > MAX_SOURCE ? `${question.slice(0, MAX_SOURCE).trimEnd()}…` : question;
  return `from “${short}”`;
}

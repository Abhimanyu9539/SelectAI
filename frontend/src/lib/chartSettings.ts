// The chart settings panel as pure logic: change a chart, check it against the result, and pick a first chart.

import type { ChartSpec, HighlightSpec, ResultColumn, SeriesSpec } from "./types";

export type SettingsChange =
  | { kind: "type"; value: ChartSpec["type"] }
  | { kind: "x"; value: string | null }
  | { kind: "y"; columns: string[] }
  | { kind: "series"; column: string; label?: string; style?: SeriesSpec["style"] }
  | { kind: "split"; value: string | null }
  | { kind: "title"; value: string }
  | { kind: "unit"; value: string | null }
  | { kind: "highlight"; value: HighlightSpec | null };

/** Returns a new spec; never changes the one it is given. */
export function applyChange(spec: ChartSpec, change: SettingsChange): ChartSpec {
  switch (change.kind) {
    case "type":
      return { ...spec, type: change.value };
    case "x":
      return { ...spec, x: change.value };
    case "y":
      return { ...spec, y: change.columns.map((column) => spec.y.find((s) => s.column === column) ?? newSeries(column)) };
    case "series":
      return {
        ...spec,
        y: spec.y.map((s) =>
          s.column === change.column ? { ...s, label: change.label ?? s.label, style: change.style ?? s.style } : s,
        ),
      };
    case "split":
      return { ...spec, split_by: change.value };
    case "title":
      return { ...spec, title: change.value };
    case "unit":
      return { ...spec, y_unit: change.value };
    case "highlight":
      return { ...spec, highlight: change.value };
  }
}

/** Why this chart can't be drawn from these columns, ready to show. Empty means it can. */
export function specProblems(spec: ChartSpec, columns: ResultColumn[]): string[] {
  const typeOf = (name: string) => columns.find((c) => c.name === name)?.type;
  const y = spec.y.map((s) => s.column);
  const named = [spec.x, ...y, spec.split_by, spec.highlight?.column ?? null].filter((name) => name !== null);
  const problems = [...new Set(named)]
    .filter((name) => typeOf(name) === undefined)
    .map((name) => `Column '${name}' isn't in this result.`);

  if (spec.type === "table") {
    return problems; // It draws nothing, so it needs no axes.
  }
  if (spec.type !== "kpi" && spec.x === null) {
    problems.push("Pick a column for the X axis.");
  }
  if (y.length === 0) {
    problems.push(spec.type === "kpi" ? "Pick the number to show." : "Pick a column for the Y axis.");
  }
  for (const name of y) {
    const type = typeOf(name);
    if (type !== undefined && type !== "number") {
      problems.push(`Column '${name}' isn't a number, so it can't be plotted.`);
    }
  }
  return problems;
}

/** The saved chart if it fits the result, else a first one. A saved query's SQL can change after its chart was saved. */
export function chartOrDefault(chart: ChartSpec | null, columns: ResultColumn[]): ChartSpec | null {
  return chart && specProblems(chart, columns).length === 0 ? chart : defaultSpecFor(columns);
}

/** A first chart for a result that has none: its first number, over its first date or else its first text column. */
export function defaultSpecFor(columns: ResultColumn[]): ChartSpec | null {
  const y = columns.find((c) => c.type === "number");
  if (y === undefined) {
    return null;
  }
  const date = columns.find((c) => c.type === "date" || c.type === "datetime");
  const x = date ?? columns.find((c) => c.type === "text");
  return {
    type: date ? "line" : "bar",
    title: x ? `${y.name} by ${x.name}` : y.name,
    x: x?.name ?? null,
    y: [newSeries(y.name)],
    split_by: null,
    y_unit: null,
    highlight: null,
    reason: date ? "line, because the x-axis is a date" : "bar, because the x-axis isn't a date",
  };
}

function newSeries(column: string): SeriesSpec {
  return { column, label: column, style: "solid" };
}

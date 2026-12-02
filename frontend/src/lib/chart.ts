// Turns the chart Select AI picked (a ChartSpec) and the rows behind it into an ECharts option.
// Pure, so it is tested without a browser; ChartView draws the result.

import type { BarSeriesOption, EChartsOption, LineSeriesOption } from "echarts";

import { specProblems } from "./chartSettings";
import type { ChartSpec, HighlightSpec, QueryResult, ResultValue, SeriesSpec } from "./types";

// Categorical colours in a fixed order, checked for colour-blind readers (the dataviz reference palette).
// Series take them in order; ECharts starts again at the first after eight.
const SERIES_COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"];
const TEXT = "#0f172a";
const MUTED = "#737373";
const GRID = "#e5e5e5";
const SURFACE = "#ffffff";
const X_AXIS = { axisLine: { lineStyle: { color: GRID } }, axisTick: { show: false } };
const DAY_LABELS = { year: "{yyyy}", month: "{d} {MMM}", day: "{d} {MMM}" };

/** True when a kpi shows every value of the result, its comparison included, so a table would only repeat them. */
export function kpiShowsWholeResult(spec: ChartSpec | null, result: QueryResult): boolean {
  if (spec?.type !== "kpi" || result.rows.length !== 1) {
    return false;
  }
  const number = spec.y[0]?.column;
  const names = result.columns.map((c) => c.name);
  return names.includes(number) && names.every((name) => name === number || name === spec.x);
}

type Row = ResultValue[];
type Plotted = { name: string; y: SeriesSpec; group: ResultValue; rows: Row[] };

/** The ECharts option for a line, bar or area chart; null for a kpi or a table, or a spec that doesn't fit the result. */
export function chartSpecToOption(spec: ChartSpec, result: QueryResult): EChartsOption | null {
  if (spec.type === "kpi" || spec.type === "table" || specProblems(spec, result.columns).length > 0) {
    return null;
  }
  const index = (name: string | null) => (name === null ? -1 : result.columns.findIndex((c) => c.name === name));
  const xi = index(spec.x);
  const xType = result.columns[xi].type;
  const xOf = (row: Row) => row[xi];

  // One series per y column, or per y column and split value, in the order the values first appear.
  const si = index(spec.split_by);
  const groups = si < 0 ? [null] : [...new Set(result.rows.map((row) => row[si]))];
  const plotted: Plotted[] = groups.flatMap((group) => {
    const rows = si < 0 ? result.rows : result.rows.filter((row) => row[si] === group);
    return spec.y.map((y) => ({
      name: si < 0 ? y.label : spec.y.length > 1 ? `${y.label} · ${group ?? "—"}` : String(group ?? "—"),
      y,
      group,
      rows,
    }));
  });
  const timeAxis = xType === "date" || xType === "datetime";
  const mark = spec.highlight && highlightPoint(spec, spec.highlight, result.rows, index, xOf, timeAxis);

  const series = plotted.map((p): LineSeriesOption | BarSeriesOption => {
    const yi = index(p.y.column);
    const data = p.rows.map((row) => [plot(xOf(row)), plot(row[yi])]);
    const markPoint =
      mark && mark.column === p.y.column && (si < 0 || mark.group === p.group)
        ? {
            symbol: "circle",
            symbolSize: 12,
            itemStyle: { borderColor: SURFACE, borderWidth: 2 },
            label: {
              formatter: mark.note,
              position: mark.below ? ("bottom" as const) : ("top" as const),
              // Wrapped, and run toward the middle, so a long note stays inside a phone-wide chart.
              align: mark.align,
              width: 120,
              overflow: "break" as const,
              color: TEXT,
              fontWeight: 600,
            },
            data: [{ name: mark.note, coord: [plot(mark.x), plot(mark.y)] }],
          }
        : undefined;
    if (spec.type === "bar") {
      return { type: "bar", name: p.name, data, barMaxWidth: 24, itemStyle: { borderRadius: [4, 4, 0, 0] }, markPoint };
    }
    return {
      type: "line",
      name: p.name,
      data,
      lineStyle: { type: p.y.style, width: 2 },
      symbol: "circle",
      symbolSize: 8,
      // A dashed line is a plan or a target: dots on it would read as a dotted line.
      showSymbol: p.y.style === "solid" && data.length <= 31,
      itemStyle: { borderColor: SURFACE, borderWidth: 2 },
      areaStyle: spec.type === "area" ? { opacity: 0.15 } : undefined,
      markPoint,
    };
  });

  // Without a title, what is under it moves up.
  const titleRoom = spec.title ? 24 : 0;
  return {
    color: SERIES_COLORS,
    title: { text: spec.title, left: 0, top: 0, textStyle: { color: TEXT, fontSize: 15, fontWeight: 600 } },
    // confine: kept inside the chart, so on a phone it never makes the page scroll sideways.
    tooltip: { trigger: "axis", confine: true, valueFormatter: (value) => (typeof value === "number" ? value.toLocaleString() : String(value)) },
    // The legend gets its own row under the title, so the two never collide on a narrow screen. Just one row: names
    // that don't fit are behind its arrows, as a second row would run over the unit and the chart.
    legend: { type: "scroll", show: series.length > 1, top: titleRoom, left: 0, textStyle: { color: TEXT } },
    grid: { left: 8, right: 16, top: titleRoom + (series.length > 1 ? 50 : 28), bottom: 8 },
    xAxis: timeAxis
        ? {
            ...X_AXIS,
            type: "time",
            // Days as "29 Nov", also on the first of a month (ECharts would print just "Dec").
            // On a phone the labels would run together, so ones that overlap are dropped.
            axisLabel: { color: MUTED, hideOverlap: true, formatter: xType === "date" ? DAY_LABELS : undefined },
            // The tooltip's heading: "6 Dec 2026", not "2026-12-06 00:00:00".
            axisPointer: { label: { formatter: ({ value }) => formatTime(Number(value), xType === "datetime") } },
          }
        : { ...X_AXIS, type: "category", axisLabel: { color: MUTED, hideOverlap: true } },
    yAxis: {
      type: "value",
      name: spec.y_unit ?? undefined,
      nameTextStyle: { color: MUTED },
      axisLabel: { color: MUTED, formatter: (value: number) => value.toLocaleString() },
      splitLine: { lineStyle: { color: GRID } },
    },
    series,
  };
}

/** Where the highlight goes: the row its rule picks, and the series and point that row is drawn as. */
function highlightPoint(
  spec: ChartSpec,
  highlight: HighlightSpec,
  rows: Row[],
  index: (name: string | null) => number,
  xOf: (row: Row) => ResultValue,
  timeAxis: boolean,
) {
  const hi = index(highlight.column);
  const numbers = rows.filter((row) => typeof row[hi] === "number");
  const row =
    highlight.rule === "lowest y"
      ? best(numbers, (a, b) => (a[hi] as number) < (b[hi] as number))
      : highlight.rule === "highest y"
        ? best(numbers, (a, b) => (a[hi] as number) > (b[hi] as number))
        : best(rows, (a, b) => greater(xOf(a), xOf(b)));
  if (row === null) {
    return null;
  }
  // The point sits on the highlighted column's series, or on the first one when that column isn't plotted.
  const column = spec.y.some((y) => y.column === highlight.column) ? highlight.column : spec.y[0].column;
  // How far along the x axis the point sits, 0 to 1: by value on a time axis, in first-seen order on a category axis.
  const x = xOf(row);
  const xs = [...new Set(rows.map(xOf))];
  const along = (timeAxis ? xs.filter((v) => greater(x, v)).length : xs.indexOf(x)) / Math.max(xs.length - 1, 1);
  const align: "left" | "center" | "right" = along < 1 / 3 ? "left" : along > 2 / 3 ? "right" : "center";
  return {
    column,
    group: spec.split_by === null ? null : row[index(spec.split_by)],
    x,
    y: row[index(column)],
    note: highlight.note,
    below: highlight.rule === "lowest y",
    align,
  };
}

/** The first row no other row beats. */
function best(rows: Row[], beats: (a: Row, b: Row) => boolean): Row | null {
  return rows.reduce<Row | null>((top, row) => (top === null || beats(row, top) ? row : top), null);
}

/** A cell as ECharts takes it. NULL is "-", which ECharts draws as a gap, not as zero. */
function plot(value: ResultValue): string | number {
  return value === null ? "-" : typeof value === "boolean" ? String(value) : value;
}

function formatTime(ms: number, withTime: boolean): string {
  const date = new Date(ms);
  const day = date.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
  return withTime ? `${day}, ${date.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })}` : day;
}

function greater(a: ResultValue, b: ResultValue): boolean {
  return typeof a === "number" && typeof b === "number" ? a > b : String(a) > String(b);
}

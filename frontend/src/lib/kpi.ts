// What a KPI tile shows: a single number, and the comparison line the SQL returned beside it.

import type { ChartSpec, QueryResult } from "./types";

// At most 1 decimal, but two digits of a number below 1: a scrap rate of 0.04 isn't 0.
const NUMBER = new Intl.NumberFormat("en-US", {
  maximumFractionDigits: 1,
  maximumSignificantDigits: 2,
  roundingPriority: "morePrecision",
});

/** The value with its unit: "57,120 t". A dash when there is none. */
export function formatKpi(value: unknown, unit: string | null): string {
  if (value === null || value === undefined) {
    return "—";
  }
  if (typeof value !== "number") {
    return String(value);
  }
  return unit ? `${NUMBER.format(value)} ${unit}` : NUMBER.format(value);
}

/** The first row's number, and under it the first row's x column: a kpi has no axis, so x names its comparison. */
export function kpiParts(spec: ChartSpec, result: QueryResult): { label: string; value: string; comparison: string | null } {
  const cell = (name: string | null | undefined) => result.rows[0]?.[result.columns.findIndex((c) => c.name === name)];
  const comparison = cell(spec.x) ?? null;
  return {
    label: spec.title,
    value: formatKpi(cell(spec.y[0]?.column), spec.y_unit),
    comparison: comparison === null ? null : String(comparison),
  };
}

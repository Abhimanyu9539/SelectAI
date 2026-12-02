import { kpiParts } from "@/lib/kpi";
import type { ChartSpec, QueryResult } from "@/lib/types";

/** A single number, large, with its title above, if it has one, and its comparison below. Whatever holds it draws the frame. */
export function KpiTile({ spec, result }: { spec: ChartSpec; result: QueryResult }) {
  const { label, value, comparison } = kpiParts(spec, result);
  return (
    <figure>
      {label && <figcaption className="text-sm text-muted-foreground">{label}</figcaption>}
      <p className="mt-1 font-heading text-3xl font-semibold tracking-tight">{value}</p>
      {comparison && <p className="mt-1 text-sm text-muted-foreground">{comparison}</p>}
    </figure>
  );
}

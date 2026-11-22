"use client";

import { BarChart, LineChart } from "echarts/charts";
import { GridComponent, LegendComponent, MarkPointComponent, TitleComponent, TooltipComponent } from "echarts/components";
import * as echarts from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";
import ReactEChartsCore from "echarts-for-react/lib/core";
import { useMemo, useRef, useState } from "react";

import { ChartActions } from "@/components/ChartActions";
import { chartSpecToOption } from "@/lib/chart";
import type { ChartSpec, QueryResult } from "@/lib/types";

// Only the parts these charts use, so the page doesn't load all of ECharts.
echarts.use([
  LineChart,
  BarChart,
  GridComponent,
  LegendComponent,
  MarkPointComponent,
  TitleComponent,
  TooltipComponent,
  CanvasRenderer,
]);

/** The chart Select AI picked: a big number for a kpi, nothing for a table (it's shown already), else ECharts
 *  with its image buttons. */
export function ChartView({ spec, result }: { spec: ChartSpec; result: QueryResult }) {
  const chart = useRef<ReactEChartsCore>(null);
  // The canvas can't read CSS, so it gets the page's font by name.
  const [fontFamily] = useState(() =>
    typeof document === "undefined" ? undefined : getComputedStyle(document.body).fontFamily,
  );
  const option = useMemo(() => {
    const built = chartSpecToOption(spec, result);
    return built && { ...built, textStyle: { fontFamily } };
  }, [spec, result, fontFamily]);

  if (spec.type === "kpi") {
    return <Kpi spec={spec} result={result} />;
  }
  if (option === null) {
    return null;
  }
  return (
    <div className="space-y-2">
      <ChartActions getInstance={() => chart.current?.getEchartsInstance()} title={spec.title} />
      <figure role="img" aria-label={`${spec.title}. The rows are in the table below.`} className="overflow-hidden rounded-xl border p-4">
        <ReactEChartsCore ref={chart} echarts={echarts} option={option} notMerge style={{ height: 320 }} />
      </figure>
    </div>
  );
}

/** The first row's first y value, large, with its label and unit. */
function Kpi({ spec, result }: { spec: ChartSpec; result: QueryResult }) {
  const y = spec.y[0];
  const index = result.columns.findIndex((c) => c.name === y?.column);
  const value = result.rows[0]?.[index];
  if (y === undefined || value === undefined) {
    return null;
  }
  return (
    <figure className="w-fit min-w-56 rounded-xl border px-5 py-4">
      <figcaption className="text-sm text-muted-foreground">{y.label}</figcaption>
      <p className="mt-1 text-5xl font-semibold tracking-tight">
        {typeof value === "number" ? value.toLocaleString() : String(value ?? "—")}
        {spec.y_unit && <span className="ml-1.5 text-xl font-medium text-muted-foreground">{spec.y_unit}</span>}
      </p>
    </figure>
  );
}

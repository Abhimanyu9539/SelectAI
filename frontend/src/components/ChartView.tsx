"use client";

import { BarChart, LineChart } from "echarts/charts";
import { GridComponent, LegendComponent, MarkPointComponent, TitleComponent, TooltipComponent } from "echarts/components";
import * as echarts from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";
import ReactEChartsCore from "echarts-for-react/lib/core";
import { useMemo, useRef, useState, type RefObject } from "react";

import { ChartActions } from "@/components/ChartActions";
import { KpiTile } from "@/components/KpiTile";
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
 *  with its image buttons. With panelRef it fills the panel it is in, which has the frame and the image buttons. */
export function ChartView({
  spec,
  result,
  panelRef,
  label = `${spec.title}. The rows are in the ${panelRef ? "Table tab" : "table below"}.`,
}: {
  spec: ChartSpec;
  result: QueryResult;
  panelRef?: RefObject<ReactEChartsCore | null>;
  /** What a screen reader says for the chart. */
  label?: string;
}) {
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
    const frame = panelRef ? "px-4 pt-1 pb-4" : "w-fit min-w-56 rounded-xl border px-5 py-4";
    return (
      <div className={frame}>
        <KpiTile spec={spec} result={result} />
      </div>
    );
  }
  if (option === null) {
    return null;
  }
  if (panelRef) {
    return (
      <figure role="img" aria-label={label} className="h-full px-4 pt-2 pb-3">
        <ReactEChartsCore ref={panelRef} echarts={echarts} option={option} notMerge style={{ height: "100%" }} />
      </figure>
    );
  }
  return (
    <div className="space-y-2">
      <ChartActions getInstance={() => chart.current?.getEchartsInstance()} title={spec.title} />
      <figure role="img" aria-label={label} className="overflow-hidden rounded-xl border p-4">
        <ReactEChartsCore ref={chart} echarts={echarts} option={option} notMerge style={{ height: 320 }} />
      </figure>
    </div>
  );
}

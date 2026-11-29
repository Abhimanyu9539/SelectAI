"use client";

import type ReactEChartsCore from "echarts-for-react/lib/core";
import { SlidersHorizontal } from "lucide-react";
import { useRef, useState, type ReactNode } from "react";

import { ChartActions } from "@/components/ChartActions";
import { ChartView } from "@/components/ChartView";
import { ResultTable, rowCount } from "@/components/ResultTable";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useResult } from "@/lib/api";
import { kpiShowsWholeResult } from "@/lib/chart";
import { defaultSpecFor, specProblems } from "@/lib/chartSettings";
import { chartFor, effectiveChart, type TurnOverride } from "@/lib/overrides";
import type { AnswerSpec, ChartSpec, ResultColumn } from "@/lib/types";
import { cn } from "@/lib/utils";

type View = "chart" | "table" | "sql";

// A table with more rows than this scrolls inside the panel.
const SHORT_TABLE = 5;

/**
 * An answer's chart, rows and SQL, one at a time, so the whole answer fits on the screen. A chart or a long table
 * marks the panel data-fill: it then takes the height the page has left. A big number or a few rows stay small.
 */
export function AnswerResult({
  resultId,
  answer,
  override,
  openChart,
  onSettings,
  sql,
}: {
  resultId: string;
  answer: AnswerSpec;
  override: TurnOverride | undefined;
  /** The chart with the open settings panel's changes, or null while the panel is closed. */
  openChart: ChartSpec | null;
  onSettings: (spec: ChartSpec, columns: ResultColumn[]) => void;
  /** The SQL tab, or null for staff, who never get SQL. */
  sql: ReactNode | null;
}) {
  const { data, isPending } = useResult(resultId);
  const chart = useRef<ReactEChartsCore>(null);
  // The tab the user chose. Until then, and when that tab is gone, the first one shows.
  const [chosen, setChosen] = useState<View | null>(null);

  const spec = data ? (openChart ?? chartFor(answer, override, data.columns)) : effectiveChart(answer, override);
  const hasRows = data !== undefined && data.rows.length > 0;
  // While the rows load, the chart's tab is there already, so the page doesn't jump when they are in.
  const canDraw = isPending || (hasRows && spec !== null && specProblems(spec, data.columns).length === 0);
  const shown: Record<View, boolean> = {
    chart: spec !== null && spec.type !== "table" && canDraw,
    // Not when the big number is the only value. An expired result says so here.
    table: isPending ? spec?.type !== "kpi" : !(data && kpiShowsWholeResult(spec, data)),
    sql: sql !== null,
  };
  const views = (["chart", "table", "sql"] as const).filter((view) => shown[view]);
  const view = chosen && shown[chosen] ? chosen : views[0];
  const labels: Record<View, string> = { chart: spec?.type === "kpi" ? "Number" : "Chart", table: "Table", sql: "SQL" };

  const plotted = shown.chart && spec?.type !== "kpi";
  const fill = plotted || (data !== undefined && data.rows.length > SHORT_TABLE);
  // An answer without a chart starts from a default one.
  const settings = hasRows ? (spec ?? defaultSpecFor(data.columns)) : null;
  const panel = cn(
    "focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring",
    fill && "absolute inset-0 overflow-auto",
  );

  return (
    <Tabs value={view} onValueChange={setChosen} data-fill={fill || undefined} className="flex-1 gap-0 border-t">
      <div className="flex min-h-11 flex-wrap items-center gap-x-1 px-3 py-1.5">
        {views.length > 1 && (
          <TabsList aria-label="Show the result as">
            {views.map((value) => (
              <TabsTrigger key={value} value={value} className="px-3 max-sm:px-2">
                {labels[value]}
              </TabsTrigger>
            ))}
          </TabsList>
        )}
        <div className="ml-auto flex items-center">
          {view === "table" && data && <p className="px-2 text-sm text-muted-foreground">{rowCount(data)}</p>}
          {/* Beside the chart, or beside the rows while there is no chart. */}
          {settings && data && view !== "sql" && (view === "chart" || !shown.chart) && (
            <Button
              variant="ghost"
              aria-expanded={openChart !== null}
              onClick={() => {
                setChosen(null); // Shows the chart it changes.
                onSettings(settings, data.columns);
              }}
            >
              <SlidersHorizontal aria-hidden data-icon="inline-start" />
              <span className="max-sm:sr-only">Chart settings</span>
            </Button>
          )}
          {view === "chart" && plotted && data && spec && (
            <ChartActions iconOnly getInstance={() => chart.current?.getEchartsInstance()} title={spec.title} />
          )}
        </div>
      </div>
      <div className={cn(fill && "relative min-h-45 flex-1")}>
        {shown.chart && (
          <TabsContent value="chart" className={panel}>
            {data && spec ? (
              <ChartView spec={spec} result={data} panelRef={chart} />
            ) : (
              <p className="p-4 text-sm text-muted-foreground">Loading the result…</p>
            )}
          </TabsContent>
        )}
        {/* These stay mounted: the table keeps its page, and SQL being edited or run isn't lost. */}
        {shown.table && (
          <TabsContent value="table" keepMounted className={panel}>
            <ResultTable resultId={resultId} inPanel />
          </TabsContent>
        )}
        {shown.sql && (
          <TabsContent value="sql" keepMounted className={panel}>
            {sql}
          </TabsContent>
        )}
      </div>
    </Tabs>
  );
}

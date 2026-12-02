"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import type ReactEChartsCore from "echarts-for-react/lib/core";
import { Clock, LoaderCircle, MessageSquare, RefreshCw } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useEffect, useRef } from "react";

import { ChartActions } from "@/components/ChartActions";
import { ChartView } from "@/components/ChartView";
import { KpiTile } from "@/components/KpiTile";
import { ReportMenu } from "@/components/ReportMenu";
import { ResultTable } from "@/components/ResultTable";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ApiError, apiFetch, useResult, type ResultUrl } from "@/lib/api";
import { chartOrDefault, specProblems } from "@/lib/chartSettings";
import { chartTypeLabel, isRefreshing, sourceLabel } from "@/lib/dashboardLayout";
import type { ChartSpec, DashboardView, ReportView, ResultColumn } from "@/lib/types";
import { cn } from "@/lib/utils";

/**
 * One report of a dashboard: its chart, number or rows, and how its latest refresh went. It fills its grid place.
 * While the layout is edited its header is what it is dragged by, so the buttons there are gone.
 */
export function ReportCard({
  dashboard,
  report,
  editing,
  openChart,
  onChartSettings,
}: {
  dashboard: DashboardView;
  report: ReportView;
  editing: boolean;
  /** The chart with the open settings panel's changes, or null while the panel isn't this report's. */
  openChart: ChartSpec | null;
  onChartSettings: (spec: ChartSpec, columns: ResultColumn[]) => void;
}) {
  const justPinned = useSearchParams().get("pinned") === report.id;
  const queryClient = useQueryClient();
  const refresh = useMutation({
    mutationFn: () => apiFetch(`/reports/${report.id}/refresh`, { method: "POST" }),
    // After a refusal too: someone else may have started a refresh.
    onSettled: () => queryClient.invalidateQueries({ queryKey: ["dashboard", dashboard.id] }),
  });
  const resultUrl: ResultUrl = (format) =>
    `/dashboards/${dashboard.id}/results/${report.last_result_id}?format=${format}`;
  const { data, error } = useResult(report.last_result_id, resultUrl);
  const chart = useRef<ReactEChartsCore>(null);

  // A report that was just pinned can be far down. And the settings panel covers part of a small screen, so the card
  // moves to the part it leaves.
  const card = useRef<HTMLElement>(null);
  const settingsOpen = openChart !== null;
  useEffect(() => {
    if (justPinned || settingsOpen) {
      card.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  }, [justPinned, settingsOpen]);

  const spec = openChart ?? report.chart_spec;
  const isKpi = spec?.type === "kpi";
  const refreshing = isRefreshing(report) || refresh.isPending;
  const waiting = report.status === "needs_approval";
  // As on the answer screen, a chart that can't be drawn from these rows leaves the rows themselves.
  const drawn =
    data && spec && spec.type !== "table" && data.rows.length > 0 && specProblems(spec, data.columns).length === 0;
  // Without a chart yet, or with one that doesn't fit, the settings start from a default one.
  const settings =
    data && data.rows.length > 0 && !waiting ? (openChart ?? chartOrDefault(report.chart_spec, data.columns)) : null;
  const problem =
    refresh.error && !(refresh.error instanceof ApiError && refresh.error.status === 409)
      ? refresh.error.message
      : report.status === "failed" && `Couldn't refresh: ${report.status_detail.reason}`;

  function body() {
    if (report.last_result_id === null) {
      return null;
    }
    if (data === undefined) {
      const expired = error instanceof ApiError && error.status === 404;
      return (
        <p className="px-4 py-2 text-sm text-muted-foreground">
          {expired
            ? "This report's data has expired. Refresh it to see it again."
            : error
              ? `Couldn't load the data: ${error.message}`
              : "Loading the data…"}
        </p>
      );
    }
    if (!drawn) {
      return <ResultTable resultId={report.last_result_id} resultUrl={resultUrl} inPanel />;
    }
    const untitled = { ...spec, title: "" }; // The card's heading is the title.
    return isKpi ? (
      <div className="px-4">
        <KpiTile spec={untitled} result={data} />
      </div>
    ) : (
      <ChartView spec={untitled} result={data} panelRef={chart} label={report.name} />
    );
  }

  return (
    <article
      ref={card}
      aria-label={report.name}
      aria-busy={refreshing}
      className={cn(
        "flex h-full scroll-mb-[50dvh] flex-col overflow-hidden rounded-2xl border bg-card shadow-sm xl:scroll-mb-4",
        (justPinned || settingsOpen) && "border-primary ring-1 ring-primary",
      )}
    >
      <header
        className={cn(
          "flex items-start gap-2 pr-2 pl-4",
          isKpi ? "pt-2" : "pt-3 pb-1",
          editing && "drag-handle cursor-grab select-none active:cursor-grabbing",
        )}
      >
        <div className={cn("min-w-0 flex-1", isKpi && "pt-1")}>
          <div className={cn("flex items-center gap-x-2", !isKpi && "flex-wrap")}>
            <h2
              title={report.name}
              className={cn(
                "max-w-full",
                isKpi ? "truncate text-sm text-muted-foreground" : "font-medium max-sm:line-clamp-2 sm:truncate",
              )}
            >
              {report.name}
            </h2>
            {justPinned && <Badge className="bg-primary/10 text-primary">Just pinned</Badge>}
          </div>
          {/* A number's tile is too low for this line. */}
          {!isKpi && (
            <p title={report.source_question} className="truncate text-sm text-muted-foreground">
              {chartTypeLabel(spec)} · {sourceLabel(report.source_question)}
            </p>
          )}
        </div>
        <div className={cn("flex shrink-0 items-center text-muted-foreground", editing && "hidden")}>
          {drawn && !isKpi && !waiting && (
            <ChartActions iconOnly getInstance={() => chart.current?.getEchartsInstance()} title={report.name} />
          )}
          <Button
            variant="ghost"
            size="icon-sm"
            title="Refresh"
            aria-label={`Refresh ${report.name}`}
            disabled={refreshing}
            onClick={() => refresh.mutate()}
          >
            <RefreshCw aria-hidden />
          </Button>
          {report.comment_count > 0 && (
            <span className="flex items-center gap-1 px-1.5 text-sm">
              <MessageSquare aria-hidden className="size-4" />
              {report.comment_count}
              <span className="sr-only">{report.comment_count === 1 ? "comment" : "comments"}</span>
            </span>
          )}
          {dashboard.is_owner && (
            <ReportMenu
              dashboardId={dashboard.id}
              report={report}
              onChartSettings={data && settings ? () => onChartSettings(settings, data.columns) : undefined}
            />
          )}
        </div>
      </header>
      {problem && !refreshing && (
        <p title={problem} className={cn("px-4 text-sm text-destructive", isKpi ? "truncate" : "line-clamp-2 pb-1")}>
          {problem}
        </p>
      )}
      <div className="relative min-h-0 flex-1">
        {waiting && !refreshing ? (
          <p className="flex h-full items-center justify-center gap-1.5 text-sm font-medium text-amber-800">
            <Clock aria-hidden className="size-4" />
            Waiting for approval
          </p>
        ) : (
          <div className={cn("h-full overflow-auto", refreshing && "opacity-40")}>{body()}</div>
        )}
        {refreshing && (
          // Beside a number, not on it. Clicks go through, so the previous data can still be used.
          <p
            className={cn(
              "pointer-events-none absolute inset-0 flex items-center",
              isKpi ? "justify-end pr-4" : "justify-center",
            )}
          >
            <span className="flex items-center gap-1.5 rounded-full border bg-card px-3 py-1 text-sm shadow-sm">
              <LoaderCircle aria-hidden className="size-3.5 animate-spin text-primary motion-reduce:animate-none" />
              Refreshing…
            </span>
          </p>
        )}
      </div>
      {report.insight && !waiting && !(isKpi && problem) && (
        <p
          title={isKpi ? report.insight : undefined}
          className={cn(isKpi ? "truncate px-4 pb-2 text-xs text-muted-foreground" : "mx-4 border-t py-3 text-sm")}
        >
          {report.insight}
        </p>
      )}
    </article>
  );
}

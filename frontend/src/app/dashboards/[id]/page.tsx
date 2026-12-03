"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Ellipsis, LoaderCircle, Plus, RefreshCw, Settings, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Suspense, use, useRef, useState } from "react";
import type { Layout } from "react-grid-layout";

import { AddReportBox } from "@/components/AddReportBox";
import { ChartSettingsPanel } from "@/components/ChartSettingsPanel";
import { DashboardGrid } from "@/components/DashboardGrid";
import { DashboardSettingsDialog } from "@/components/DashboardSettingsDialog";
import { DashboardShareDialog } from "@/components/DashboardShareDialog";
import { DeleteDialog } from "@/components/DeleteDialog";
import { ReportCard } from "@/components/ReportCard";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { ApiError, apiFetch } from "@/lib/api";
import { anyRefreshing, fromGridLayout, isRefreshing, refreshedLabel, toGridLayout } from "@/lib/dashboardLayout";
import { scheduleLabel } from "@/lib/schedule";
import type { ChartSpec, DashboardView, ResultColumn } from "@/lib/types";
import { useChangeReport } from "@/lib/useChangeReport";
import { useSubmit } from "@/lib/useSubmit";
import { cn } from "@/lib/utils";

const POLL_MS = 2000;

/** The report chart open in the settings panel, with the changes that aren't saved yet. */
type EditedChart = { reportId: string; spec: ChartSpec; columns: ResultColumn[] };

export default function DashboardPage({ params }: PageProps<"/dashboards/[id]">) {
  // The id is only known per request, so the page shell prerenders this fallback.
  return (
    <Suspense fallback={<Loading />}>
      <DashboardById params={params} />
    </Suspense>
  );
}

function Loading() {
  return <p className="px-6 py-10 text-muted-foreground">Loading the dashboard…</p>;
}

function DashboardById({ params }: Pick<PageProps<"/dashboards/[id]">, "params">) {
  const { id } = use(params);
  const dashboard = useQuery({
    queryKey: ["dashboard", id],
    queryFn: () => apiFetch<DashboardView>(`/dashboards/${id}`),
    // A refresh runs in the background, so the page asks how it is going until every report is done.
    refetchInterval: ({ state }) => (state.data && anyRefreshing(state.data.reports) ? POLL_MS : false),
  });

  const status = dashboard.error instanceof ApiError ? dashboard.error.status : null;
  const refused = status === 403 || status === 404;
  // One failed check doesn't close an open dashboard: a layout or a chart being edited would be lost.
  if (dashboard.data && !refused) {
    // Fresh edits for each dashboard.
    return <Dashboard key={id} dashboard={dashboard.data} />;
  }
  if (dashboard.isPending) {
    return <Loading />;
  }
  return (
    <main className="mx-auto w-full max-w-3xl px-6 py-14">
      <h1 className="font-heading text-2xl font-semibold">This dashboard can&apos;t be opened</h1>
      <p className="mt-2 text-muted-foreground">
        {status === 404 ? "This dashboard doesn't exist or isn't shared with you." : dashboard.error?.message}
      </p>
      <Link href="/dashboards" className="mt-6 inline-block font-medium text-primary underline-offset-4 hover:underline">
        All dashboards
      </Link>
    </main>
  );
}

function Dashboard({ dashboard }: { dashboard: DashboardView }) {
  const { id, name, folder, connection_name, is_owner, reports, last_refreshed_at, schedule } = dashboard;
  const queryClient = useQueryClient();
  const reload = () => queryClient.invalidateQueries({ queryKey: ["dashboard", id] });
  const refreshAll = useMutation({
    mutationFn: () => apiFetch(`/dashboards/${id}/refresh`, { method: "POST" }),
    onSettled: reload,
  });
  const refreshing = refreshAll.isPending || anyRefreshing(reports);

  // null while the layout isn't being edited.
  const [layout, setLayout] = useState<Layout | null>(null);
  const saving = useSubmit();
  const changeReport = useChangeReport(id);
  const [chart, setChart] = useState<EditedChart | null>(null);
  // The report of the open settings panel. Gone when it was removed in the meantime.
  const charted = reports.find((r) => r.id === chart?.reportId);

  function editLayout() {
    setChart(null);
    setLayout(toGridLayout(reports));
  }

  async function saveLayout(edited: Layout) {
    const items = fromGridLayout(toGridLayout(reports, edited));
    await apiFetch(`/dashboards/${id}/layout`, { method: "PUT", body: JSON.stringify(items) });
    await reload();
    setLayout(null);
  }

  async function resetChart({ reportId, columns }: EditedChart, saved: ChartSpec | null) {
    await changeReport(reportId, { chart_spec: saved });
    setChart(saved && { reportId, columns, spec: saved });
  }

  const question = useRef<HTMLInputElement>(null);
  function goToAddReport() {
    question.current?.focus({ preventScroll: true });
    question.current?.scrollIntoView({ behavior: "smooth", block: "center" });
  }

  const problem = layout ? saving.error : refreshAll.error?.message;

  return (
    <main>
      <div className="border-b bg-card">
        <div className="mx-auto flex max-w-screen-2xl flex-wrap items-center justify-between gap-x-6 gap-y-3 px-4 py-4 sm:px-6">
          <div className="min-w-0">
            <nav aria-label="Breadcrumb" className="text-sm text-muted-foreground">
              <Link href="/dashboards" className="underline-offset-4 hover:underline">
                Dashboards
              </Link>
              {folder && ` / ${folder}`}
            </nav>
            <h1 className="font-heading text-2xl font-semibold tracking-tight break-words">{name}</h1>
            <p className="mt-0.5 text-sm text-muted-foreground">
              {layout
                ? "Drag a report by its name to move it, and by its right or bottom edge to resize it."
                : `${reports.length} ${reports.length === 1 ? "report" : "reports"} · ${connection_name} · last refreshed ${refreshedLabel(last_refreshed_at, new Date())} · ${scheduleLabel(schedule)}`}
            </p>
          </div>
          {layout ? (
            <div className="flex items-center gap-2">
              <Button variant="outline" size="lg" disabled={saving.pending} onClick={() => setLayout(null)}>
                Cancel
              </Button>
              <Button size="lg" disabled={saving.pending} onClick={() => saving.submit(() => saveLayout(layout))}>
                Save layout
              </Button>
            </div>
          ) : (
            <div className="flex flex-wrap items-center gap-2">
              <Button
                variant="outline"
                size="lg"
                disabled={refreshAll.isPending || reports.every(isRefreshing)}
                onClick={() => refreshAll.mutate()}
              >
                {refreshing ? (
                  <LoaderCircle aria-hidden data-icon="inline-start" className="animate-spin motion-reduce:animate-none" />
                ) : (
                  <RefreshCw aria-hidden data-icon="inline-start" />
                )}
                Refresh all
              </Button>
              {is_owner && (
                <>
                  {/* Not on a phone, where the reports are stacked instead. */}
                  <Button
                    variant="outline"
                    size="lg"
                    disabled={reports.length === 0}
                    onClick={editLayout}
                    className="max-sm:hidden"
                  >
                    Edit layout
                  </Button>
                  <DashboardShareDialog dashboardId={id} />
                  <Button size="lg" onClick={goToAddReport}>
                    <Plus aria-hidden data-icon="inline-start" />
                    Add report
                  </Button>
                  <DashboardMenu dashboard={dashboard} />
                </>
              )}
            </div>
          )}
        </div>
      </div>
      <div className="mx-auto max-w-screen-2xl space-y-4 px-4 py-6 sm:px-6">
        {problem && (
          <Alert variant="destructive">
            <AlertDescription>{problem}</AlertDescription>
          </Alert>
        )}
        {reports.length === 0 ? (
          <div className="rounded-2xl border border-dashed bg-card px-6 py-12 text-center">
            <p className="font-medium">No reports yet</p>
            <p className="mt-1 text-sm text-muted-foreground">
              {is_owner ? "Ask a question below to add the first one." : "The reports on this dashboard show up here."}
            </p>
          </div>
        ) : (
          // The settings are beside the grid, or on a smaller screen a sheet over the bottom half, as on the answer page.
          <div className={cn(charted && "grid gap-6 max-xl:pb-[50dvh] xl:grid-cols-[minmax(0,1fr)_20rem]")}>
            <div className="min-w-0">
              <DashboardGrid
                reports={reports}
                edited={layout}
                // Cancel moves the reports back, which must not start a new edit.
                onLayoutChange={(changed) => setLayout((open) => open && changed)}
              >
                {(report) => (
                  <ReportCard
                    dashboard={dashboard}
                    report={report}
                    editing={layout !== null}
                    openChart={chart?.reportId === report.id ? chart.spec : null}
                    onChartSettings={(spec, columns) => setChart({ reportId: report.id, spec, columns })}
                  />
                )}
              </DashboardGrid>
            </div>
            {chart && charted && (
              <aside className="max-xl:fixed max-xl:inset-x-0 max-xl:bottom-0 max-xl:z-20 max-xl:max-h-[50dvh] max-xl:overflow-y-auto xl:sticky xl:top-6 xl:max-h-[calc(100dvh-3rem)] xl:self-start xl:overflow-y-auto">
                <ChartSettingsPanel
                  key={charted.id}
                  onCard
                  spec={chart.spec}
                  columns={chart.columns}
                  pick={null}
                  onChange={(spec) => setChart({ ...chart, spec })}
                  onSave={(chart_spec) => changeReport(charted.id, { chart_spec })}
                  onReset={() => resetChart(chart, charted.saved_chart_spec)}
                  onClose={() => setChart(null)}
                />
              </aside>
            )}
          </div>
        )}
        {/* It leaves this page, and a layout being edited isn't saved yet. */}
        {is_owner && !layout && <AddReportBox dashboard={dashboard} inputRef={question} />}
      </div>
    </main>
  );
}

/** The ⋯ beside the dashboard's buttons, for its owner. */
function DashboardMenu({ dashboard }: { dashboard: DashboardView }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [dialog, setDialog] = useState<"settings" | "delete" | null>(null);
  const close = () => setDialog(null);

  return (
    <>
      <DropdownMenu modal={false}>
        <DropdownMenuTrigger aria-label="Dashboard menu" render={<Button variant="outline" size="icon-lg" title="More" />}>
          <Ellipsis aria-hidden />
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-52">
          <DropdownMenuItem onClick={() => setDialog("settings")}>
            <Settings aria-hidden />
            Dashboard settings
          </DropdownMenuItem>
          <DropdownMenuItem variant="destructive" onClick={() => setDialog("delete")}>
            <Trash2 aria-hidden />
            Delete dashboard
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>

      <DashboardSettingsDialog
        open={dialog === "settings"}
        dashboard={dashboard}
        onDone={(saved) => {
          queryClient.setQueryData(["dashboard", dashboard.id], saved);
          close();
        }}
        onClose={close}
      />
      <DeleteDialog
        url={dialog === "delete" ? `/dashboards/${dashboard.id}` : null}
        title="Delete this dashboard?"
        onDeleted={async () => {
          await queryClient.invalidateQueries({ queryKey: ["dashboards"] });
          router.push("/dashboards");
        }}
        onClose={close}
      >
        &ldquo;{dashboard.name}&rdquo; will be deleted for everyone it is shared with, with its reports and their
        comments. This can&rsquo;t be undone. The saved queries stay.
      </DeleteDialog>
    </>
  );
}

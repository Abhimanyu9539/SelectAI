import { useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "./api";
import type { ReportView } from "./types";

/** What goes on the dashboard: a turn's answer, or a saved query. */
export type ReportSource = AnswerRef | { saved_query_id: string };
type AnswerRef = { conversation_id: string; turn: number };

/** Adds a report to a dashboard. Gives the page to see it on, where it is marked as just pinned. */
export function useAddReport() {
  const pinned = usePinned();
  return async (dashboardId: string, report: ReportSource & Partial<Pick<ReportView, "name" | "refresh_mode">>) => {
    const { id } = await apiFetch<ReportView>(`/dashboards/${dashboardId}/reports`, {
      method: "POST",
      body: JSON.stringify(report),
    });
    return pinned(dashboardId, id);
  };
}

/** Shows a turn's answer in a report the dashboard already has. Gives the page to see it on, like useAddReport. */
export function useReplaceReport() {
  const pinned = usePinned();
  return async (dashboardId: string, reportId: string, answer: AnswerRef) => {
    await apiFetch(`/reports/${reportId}/source`, { method: "PUT", body: JSON.stringify(answer) });
    return pinned(dashboardId, reportId);
  };
}

function usePinned() {
  const queryClient = useQueryClient();
  return async (dashboardId: string, reportId: string) => {
    // A pinned answer becomes a saved query too.
    const changed = [["dashboard", dashboardId], ["dashboards"], ["saved-queries"]];
    await Promise.all(changed.map((queryKey) => queryClient.invalidateQueries({ queryKey })));
    return `/dashboards/${dashboardId}?pinned=${reportId}`;
  };
}

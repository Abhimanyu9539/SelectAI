import { useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "./api";
import type { ReportView } from "./types";

/** What goes on the dashboard: a turn's answer, or a saved query. */
export type ReportSource = { conversation_id: string; turn: number } | { saved_query_id: string };

/** Adds a report to a dashboard. Gives the page to see it on, where it is marked as just pinned. */
export function useAddReport() {
  const queryClient = useQueryClient();
  return async (dashboardId: string, report: ReportSource & Partial<Pick<ReportView, "name" | "refresh_mode">>) => {
    const { id } = await apiFetch<ReportView>(`/dashboards/${dashboardId}/reports`, {
      method: "POST",
      body: JSON.stringify(report),
    });
    // A pinned answer becomes a saved query too.
    const changed = [["dashboard", dashboardId], ["dashboards"], ["saved-queries"]];
    await Promise.all(changed.map((queryKey) => queryClient.invalidateQueries({ queryKey })));
    return `/dashboards/${dashboardId}?pinned=${id}`;
  };
}

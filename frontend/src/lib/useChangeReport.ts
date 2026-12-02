import { useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "./api";
import type { ReportView } from "./types";

export type ReportChange = Partial<Pick<ReportView, "name" | "chart_spec" | "refresh_mode">>;

/** Changes a report of this dashboard, then gets the dashboard as it is now. */
export function useChangeReport(dashboardId: string) {
  const queryClient = useQueryClient();
  return async (reportId: string, change: ReportChange) => {
    await apiFetch(`/reports/${reportId}`, { method: "PATCH", body: JSON.stringify(change) });
    await queryClient.invalidateQueries({ queryKey: ["dashboard", dashboardId] });
  };
}

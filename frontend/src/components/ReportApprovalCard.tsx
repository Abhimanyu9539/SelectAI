"use client";

import { useQueryClient } from "@tanstack/react-query";
import { Clock } from "lucide-react";
import { useRouter } from "next/navigation";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { apiFetch } from "@/lib/api";
import { approvalMessage } from "@/lib/approvalText";
import type { DashboardView, ReportView } from "@/lib/types";
import { useSubmit } from "@/lib/useSubmit";
import { cn } from "@/lib/utils";

/** In place of a report's data while its query is over the owner's scan limit: let it run, or ask for less. */
export function ReportApprovalCard({
  dashboard,
  report,
  compact,
  editing,
}: {
  dashboard: DashboardView;
  report: Extract<ReportView, { status: "needs_approval" }>;
  /** In a number's tile, which is only two rows high. */
  compact: boolean;
  /** While the layout is edited there are no buttons, as elsewhere on the card. */
  editing: boolean;
}) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const { pending, error, submit } = useSubmit();
  const { is_owner: isOwner, can_approve: canApprove, owner_name: ownerName } = dashboard;
  const detail = report.status_detail;
  const reads = `Reads ${detail.tables.join(", ")} · ${detail.estimated_time}`;

  async function approve() {
    try {
      await apiFetch(`/reports/${report.id}/approve`, { method: "POST" });
    } finally {
      // After a refusal too: someone else may have approved it already.
      await queryClient.invalidateQueries({ queryKey: ["dashboard", dashboard.id] });
    }
  }

  /** Asks the question again for less. The answer page puts the answer in this report and comes back here. */
  async function narrow() {
    const { conversation_id } = await apiFetch<{ conversation_id: string }>(`/reports/${report.id}/narrow`, {
      method: "POST",
    });
    router.push(`/c/${conversation_id}?replaceReport=${report.id}&dashboard=${dashboard.id}`);
  }

  const size = compact ? "xs" : "lg";

  return (
    <div className={cn("h-full", compact ? "px-2 pb-1.5" : "px-4 pt-1 pb-4")}>
      <div
        className={cn(
          "flex h-full flex-col justify-center overflow-hidden rounded-xl border border-amber-300 bg-amber-50 text-amber-950",
          compact ? "gap-1.5 px-2 py-1 text-xs leading-tight" : "gap-3 p-4 text-sm",
        )}
      >
        {/* In a small card the text scrolls and the buttons stay in sight. */}
        <div className={cn("min-h-0 overflow-auto", !compact && "space-y-3")}>
          {!compact && (
            <Badge className="h-6 bg-card px-2.5 text-amber-800">
              <Clock aria-hidden />
              Waiting for approval
            </Badge>
          )}
          {error && (
            <p role="alert" className="text-destructive">
              {error}
            </p>
          )}
          <p title={compact ? reads : undefined}>{approvalMessage(detail, { isOwner, canApprove }, ownerName)}</p>
          {!compact && <p className="text-xs text-amber-800">{reads}</p>}
        </div>
        {canApprove && !editing && (
          <div className={cn("flex shrink-0 flex-wrap", compact ? "gap-1.5" : "gap-2")}>
            <Button size={size} disabled={pending} onClick={() => submit(approve)}>
              Approve and run
            </Button>
            {isOwner && (
              <Button variant="outline" size={size} disabled={pending} onClick={() => submit(narrow)}>
                Limit to last 7 days
              </Button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

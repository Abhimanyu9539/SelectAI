import { TriangleAlert } from "lucide-react";

import { Button } from "@/components/ui/button";
import type { RunApproval } from "@/lib/types";

/** Asks before a query over the user's scan limit runs. Like GoAheadCard, for a query run without the agent. */
export function ApprovalPrompt({
  approval,
  onRun,
  onCancel,
}: {
  approval: RunApproval;
  onRun: () => void;
  onCancel: () => void;
}) {
  return (
    <div className="space-y-4">
      <div role="alert" className="flex gap-3 rounded-xl border border-amber-300 bg-amber-50 p-4 text-amber-950">
        <TriangleAlert aria-hidden className="mt-0.5 size-5 shrink-0 text-amber-600" />
        <div className="space-y-1">
          <p className="font-semibold">This query is bigger than usual</p>
          <p>
            It would scan about {approval.rows_scanned_estimate.toLocaleString()} rows; your limit is{" "}
            {approval.scan_limit.toLocaleString()}.
          </p>
          <p>Expected time: {approval.estimated_time}.</p>
        </div>
      </div>

      <p className="flex flex-wrap items-center gap-1.5 text-sm">
        <span className="text-muted-foreground">Tables</span>
        {approval.tables.map((table) => (
          <span key={table} className="rounded-md bg-muted px-1.5 py-0.5 font-mono text-xs">
            {table}
          </span>
        ))}
      </p>

      <div className="flex flex-wrap gap-2">
        <Button size="lg" onClick={onRun}>
          Run anyway
        </Button>
        <Button size="lg" variant="outline" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </div>
  );
}

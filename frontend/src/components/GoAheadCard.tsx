"use client";

import { TriangleAlert } from "lucide-react";
import dynamic from "next/dynamic";
import { useId, useState } from "react";

import { Button } from "@/components/ui/button";
import { useMe } from "@/lib/api";
import type { ApprovalRequest } from "@/lib/events";
import { useReply } from "@/lib/useReply";

// The editor loads only when an admin opens the SQL, so staff never download it.
const SqlCode = dynamic(() => import("./SqlCode"), { ssr: false });

/** Select AI's request to run a query over the user's scan limit: run it, run the narrower one, or cancel. */
export function GoAheadCard({
  conversationId,
  request,
  reconnect,
}: {
  conversationId: string;
  request: ApprovalRequest;
  reconnect: () => void;
}) {
  const me = useMe();
  const { sent, error, send } = useReply(conversationId, reconnect);
  const [showSql, setShowSql] = useState(false);
  const sqlId = useId();
  // Staff never get SQL from the API; the toggle is for admins, and only shows what is already here.
  const canShowSql = me.data?.role === "admin" && Boolean(request.sql);

  return (
    <div className="space-y-4">
      <div className="flex gap-3 rounded-xl border border-amber-300 bg-amber-50 p-4 text-amber-950">
        <TriangleAlert aria-hidden className="mt-0.5 size-5 shrink-0 text-amber-600" />
        <div className="space-y-1">
          <p className="font-semibold">This query is bigger than usual</p>
          <p>{request.reason}</p>
          <p>
            This query would scan about {request.rows_scanned_estimate.toLocaleString()} rows; your limit is{" "}
            {request.scan_limit.toLocaleString()}.
          </p>
          {request.estimated_time && <p>Expected time: {request.estimated_time}.</p>}
        </div>
      </div>

      {request.tables.length > 0 && (
        <p className="flex flex-wrap items-center gap-1.5 text-sm">
          <span className="text-muted-foreground">Tables</span>
          {request.tables.map((table) => (
            <span key={table} className="rounded-md bg-muted px-1.5 py-0.5 font-mono text-xs">
              {table}
            </span>
          ))}
        </p>
      )}

      <div className="flex flex-wrap gap-2">
        <Button size="lg" disabled={sent} onClick={() => send({ decision: "run" })}>
          Run anyway
        </Button>
        <Button size="lg" variant="outline" disabled={sent} onClick={() => send({ decision: "narrower" })}>
          {request.narrower.label}
        </Button>
        <Button size="lg" variant="outline" disabled={sent} onClick={() => send({ decision: "cancel" })}>
          Cancel
        </Button>
        {canShowSql && (
          <Button
            size="lg"
            variant="ghost"
            aria-expanded={showSql}
            aria-controls={sqlId}
            onClick={() => setShowSql(!showSql)}
          >
            {showSql ? "Hide SQL" : "Show SQL first"}
          </Button>
        )}
      </div>

      {canShowSql && showSql && (
        <div id={sqlId} className="space-y-3">
          <SqlBlock title="The query to run" sql={request.sql} />
          <SqlBlock title={request.narrower.label} sql={request.narrower.sql} />
        </div>
      )}

      {error && (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      )}
      <p className="text-sm text-muted-foreground">Select AI asks before any query that reads more rows than your limit.</p>
    </div>
  );
}

function SqlBlock({ title, sql }: { title: string; sql?: string }) {
  if (!sql) {
    return null;
  }
  return (
    <section aria-label={title} className="overflow-hidden rounded-xl border">
      <p className="border-b bg-muted/50 px-4 py-2 text-sm font-semibold">{title}</p>
      <div className="bg-slate-900 text-sm">
        <SqlCode value={sql} />
      </div>
    </section>
  );
}

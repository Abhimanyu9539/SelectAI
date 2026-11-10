import { Check } from "lucide-react";
import type { ReactNode } from "react";

import type { QueryDetails as Details } from "@/lib/types";

/** The facts about the query behind the latest answer. */
export function QueryDetails({
  database,
  engine,
  query,
  steps,
}: {
  database: string;
  engine: string;
  query: Details | null;
  steps: number;
}) {
  const rows: [string, ReactNode][] = [
    ["Database", database],
    ["Engine", engine],
    ["Access", "Read-only"],
  ];
  if (query?.duration_s != null) {
    rows.push(["Run time", `${query.duration_s.toFixed(2)} s`]);
  }
  if (query?.rows_returned != null) {
    rows.push(["Rows", `${query.rows_returned.toLocaleString()}${query.truncated ? " (capped)" : ""}`]);
  }
  if (query?.rows_scanned_estimate != null) {
    rows.push(["Rows scanned", `about ${query.rows_scanned_estimate.toLocaleString()}`]);
  }
  rows.push(["Agent steps", steps]);

  return (
    <Panel title="Query details">
      <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-1 text-sm">
        {rows.map(([name, value]) => (
          <div key={name} className="contents">
            <dt className="text-muted-foreground">{name}</dt>
            <dd className="min-w-0 break-words">{value}</dd>
          </div>
        ))}
      </dl>
    </Panel>
  );
}

/** The tables the answer read, as Select AI reported them. */
export function TablesUsed({ tables }: { tables: string[] }) {
  if (tables.length === 0) {
    return null;
  }
  return (
    <Panel title="Tables used">
      <ul className="flex flex-wrap gap-1.5">
        {tables.map((table) => (
          <li key={table} className="rounded-md bg-muted px-2 py-0.5 font-mono text-xs">
            {table}
          </li>
        ))}
      </ul>
    </Panel>
  );
}

const GUARDRAILS = ["SELECT statements only", "Row cap of 1,000", "30-second timeout", "Asks before large scans"];

/** The limits every query runs under. */
export function Guardrails() {
  return (
    <Panel title="Guardrails on every run">
      <ul className="space-y-1 text-sm">
        {GUARDRAILS.map((rule) => (
          <li key={rule} className="flex items-center gap-2">
            <Check aria-hidden className="size-4 shrink-0 text-emerald-600" />
            {rule}
          </li>
        ))}
      </ul>
    </Panel>
  );
}

function Panel({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="rounded-xl border bg-card p-4">
      <h2 className="mb-2 font-heading text-sm font-semibold">{title}</h2>
      {children}
    </section>
  );
}

import { Database } from "lucide-react";

import { engineName } from "@/lib/format";
import type { Connection } from "@/lib/types";
import { cn } from "@/lib/utils";

/** One card per database the user can ask about. */
export function ConnectedDatabases({ connections }: { connections: Connection[] }) {
  return (
    <section className="mt-10">
      <h2 className="text-sm font-semibold text-muted-foreground">Connected databases</h2>
      {connections.length === 0 ? (
        <p className="mt-3 rounded-xl border bg-card px-5 py-4 text-muted-foreground">
          You don&apos;t have access to a database yet. Ask your admin to give you access.
        </p>
      ) : (
        <ul className="mt-3 grid gap-3 sm:grid-cols-2">
          {connections.map((c) => {
            const ok = c.status === "ok";
            return (
              <li key={c.id} className="flex items-center gap-4 rounded-xl border bg-card px-5 py-4 shadow-sm">
                <span className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
                  <Database aria-hidden className="size-5" />
                </span>
                <div className="min-w-0 flex-1">
                  <p className="truncate font-mono font-medium">{c.name}</p>
                  <p className="text-sm text-muted-foreground">
                    {engineName(c.engine)} · {c.table_count} {c.table_count === 1 ? "table" : "tables"}
                  </p>
                </div>
                <span className={cn("flex items-center gap-2 text-sm", ok ? "text-emerald-700" : "text-muted-foreground")}>
                  <span aria-hidden className={cn("size-2 rounded-full", ok ? "bg-emerald-500" : "bg-slate-400")} />
                  {ok ? "Connected" : "Off"}
                </span>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

"use client";

import { Check, Copy, Pencil } from "lucide-react";
import dynamic from "next/dynamic";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { useMe } from "@/lib/api";
import type { QueryDetails } from "@/lib/types";
import { useSubmit } from "@/lib/useSubmit";

// The editor loads only when an admin's panel shows, so staff never download it.
const SqlCode = dynamic(() => import("./SqlCode"), { ssr: false });

const COPY_LABELS = { idle: "Copy", copied: "Copied", failed: "Couldn't copy" };

/**
 * The SQL behind an answer or a saved query, for admins. Staff never get SQL from the API, so for them there is no
 * panel. With onSave, the admin can edit it.
 */
export function SqlPanel({
  query,
  engine,
  title = "Generated SQL",
  onSave,
}: {
  query: Pick<QueryDetails, "sql"> | null;
  engine: string;
  title?: string;
  onSave?: (sql: string) => Promise<void>;
}) {
  const me = useMe();
  const [copy, setCopy] = useState<keyof typeof COPY_LABELS>("idle");
  const [editing, setEditing] = useState(false);
  const sql = query?.sql;
  if (me.data?.role !== "admin" || !sql) {
    return null;
  }

  function copySql(text: string) {
    navigator.clipboard.writeText(text).then(
      () => setCopy("copied"),
      () => setCopy("failed"),
    );
    setTimeout(() => setCopy("idle"), 2000);
  }

  return (
    <section aria-label={title} className="overflow-hidden rounded-xl border">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b bg-muted/50 py-2 pr-2 pl-4">
        <p className="text-sm">
          <span className="font-semibold whitespace-nowrap">{title}</span>{" "}
          <span className="whitespace-nowrap text-muted-foreground">· {[engine, "read-only"].filter(Boolean).join(" · ")}</span>
        </p>
        {!editing && (
          <div className="flex gap-2">
            {onSave && (
              <Button variant="outline" onClick={() => setEditing(true)}>
                <Pencil aria-hidden data-icon="inline-start" />
                Edit SQL
              </Button>
            )}
            <Button variant="outline" onClick={() => copySql(sql)}>
              {copy === "copied" ? <Check aria-hidden data-icon="inline-start" /> : <Copy aria-hidden data-icon="inline-start" />}
              <span aria-live="polite">{COPY_LABELS[copy]}</span>
            </Button>
          </div>
        )}
      </div>
      {editing && onSave && <SqlEditor sql={sql} onSave={onSave} onClose={() => setEditing(false)} />}
      {!editing && (
        <div className="bg-slate-900 text-sm">
          <SqlCode value={sql} />
        </div>
      )}
    </section>
  );
}

/** The SQL to change. It closes once it is saved; a refused change stays, with the reason under it. */
function SqlEditor({ sql, onSave, onClose }: { sql: string; onSave: (sql: string) => Promise<void>; onClose: () => void }) {
  const [draft, setDraft] = useState(sql);
  const { pending, error, submit } = useSubmit();

  return (
    <>
      <div className="bg-slate-900 text-sm">
        <SqlCode value={draft} onChange={setDraft} />
      </div>
      <div className="space-y-2 border-t p-3 text-sm">
        {error && (
          <p role="alert" className="text-destructive">
            {error}
          </p>
        )}
        <div className="flex flex-wrap items-center gap-2">
          <Button
            disabled={pending || draft === sql}
            onClick={() =>
              submit(async () => {
                await onSave(draft);
                onClose();
              })
            }
          >
            Save SQL
          </Button>
          <Button variant="outline" disabled={pending} onClick={onClose}>
            Cancel
          </Button>
          <p className="text-muted-foreground">Run uses the SQL that was last saved.</p>
        </div>
      </div>
    </>
  );
}

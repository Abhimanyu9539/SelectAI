"use client";

import { Check, Copy, LoaderCircle, Pencil, Play } from "lucide-react";
import dynamic from "next/dynamic";
import { useState } from "react";

import { ApprovalPrompt } from "@/components/ApprovalPrompt";
import { Button } from "@/components/ui/button";
import { useMe } from "@/lib/api";
import type { QueryDetails } from "@/lib/types";
import { useDirectRun } from "@/lib/useDirectRun";
import { useSubmit } from "@/lib/useSubmit";

// The editor loads only when an admin's panel shows, so staff never download it.
const SqlCode = dynamic(() => import("./SqlCode"), { ssr: false });

// In a panel the code scrolls, so the buttons under it stay in sight.
const CODE = "min-h-24 flex-1 overflow-auto bg-slate-900 text-sm";
const COPY_LABELS = { idle: "Copy", copied: "Copied", failed: "Couldn't copy" };

/** The answer an edited query runs for. onRan shows its new result. */
type EditedAnswer = { connectionId: string; conversationId: string; turn: number; onRan: () => Promise<void> };

/**
 * The SQL behind an answer or a saved query, for admins. Staff never get SQL from the API, so for them there is no
 * panel. The admin can edit it with onSave, which saves it, or with answer, which runs it for that answer.
 * inPanel: it fills a panel that has its own frame.
 */
export function SqlPanel({
  query,
  engine,
  title = "Generated SQL",
  onSave,
  answer,
  inPanel = false,
}: {
  query: Pick<QueryDetails, "sql"> | null;
  engine: string;
  title?: string;
  onSave?: (sql: string) => Promise<void>;
  answer?: EditedAnswer;
  inPanel?: boolean;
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
    <section aria-label={title} className={inPanel ? "flex h-full flex-col border-t" : "overflow-hidden rounded-xl border"}>
      <div className="flex flex-wrap items-center justify-between gap-2 border-b bg-muted/50 py-2 pr-2 pl-4">
        <p className="text-sm">
          <span className="font-semibold whitespace-nowrap">{title}</span>{" "}
          <span className="whitespace-nowrap text-muted-foreground">· {[engine, "read-only"].filter(Boolean).join(" · ")}</span>
        </p>
        {!editing && (
          <div className="flex gap-2">
            {(onSave || answer) && (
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
      {editing && answer && <SqlRunner sql={sql} answer={answer} onClose={() => setEditing(false)} />}
      {!editing && (
        <div className={CODE}>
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
      <div className={CODE}>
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

/** The SQL to change and run. A refused or failed query stays, with the reason under it, and changes nothing. */
function SqlRunner({ sql, answer, onClose }: { sql: string; answer: EditedAnswer; onClose: () => void }) {
  const [draft, setDraft] = useState(sql);
  const { phase, view, run, approve, reset } = useDirectRun({
    runUrl: "/queries/run",
    approveUrl: "/queries/approve",
    body: {
      connection_id: answer.connectionId,
      sql: draft,
      conversation_id: answer.conversationId,
      turn: answer.turn,
    },
    onDone: answer.onRan,
  });
  const running = phase === "running";

  function change(next: string) {
    setDraft(next);
    if (phase === "approval") {
      reset(); // The go-ahead would be for SQL whose size nobody checked.
    }
  }

  return (
    <>
      <div className={CODE}>
        <SqlCode value={draft} onChange={running ? undefined : change} />
      </div>
      <div className="space-y-3 border-t p-3 text-sm">
        {phase === "failed" && (
          <p role="alert" className="text-destructive">
            {view?.reason ?? "The query failed."}
          </p>
        )}
        {phase === "approval" && view?.approval ? (
          <ApprovalPrompt approval={view.approval} onRun={approve} onCancel={reset} />
        ) : (
          <div className="flex flex-wrap items-center gap-2">
            <Button disabled={running || draft === sql} onClick={run}>
              {running ? (
                <LoaderCircle aria-hidden data-icon="inline-start" className="animate-spin motion-reduce:animate-none" />
              ) : (
                <Play aria-hidden data-icon="inline-start" />
              )}
              Run edited SQL
            </Button>
            <Button variant="outline" disabled={running} onClick={onClose}>
              Cancel
            </Button>
            <p role="status" className="text-muted-foreground">
              {running
                ? "Running the query. A large one can take a few minutes."
                : "The result replaces this answer's table and chart."}
            </p>
          </div>
        )}
      </div>
    </>
  );
}

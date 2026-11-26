"use client";

import dynamic from "next/dynamic";
import { Fragment, type ReactNode } from "react";

import { Badge } from "@/components/ui/badge";
import { applyEvent, emptyView } from "@/lib/events";
import { messageLabel } from "@/lib/trace";
import type { Trace, TraceRun } from "@/lib/types";

const SqlCode = dynamic(() => import("./SqlCode"), { ssr: false });

/** Everything stored about a conversation: each question's steps, the queries, and the messages with the model. */
export function TraceView({ trace, ratedTurn }: { trace: Trace; ratedTurn: number }) {
  const { turns } = trace.events.reduce(applyEvent, emptyView);
  return (
    <div className="space-y-6">
      <Section title="Steps">
        <ol className="space-y-4">
          {turns.map((turn) => (
            <li key={turn.turn}>
              <p className="flex flex-wrap items-center gap-2 font-medium">
                {turn.question}
                {turns.length > 1 && turn.turn === ratedTurn && <Badge>Rated answer</Badge>}
              </p>
              <ol className="mt-1.5 space-y-1">
                {turn.steps.map((step) => (
                  <li key={step.stepId} className="flex flex-wrap gap-x-3">
                    <span className="w-20 font-mono text-xs leading-5 text-muted-foreground">{step.kind}</span>
                    {step.label}
                  </li>
                ))}
              </ol>
              {turn.steps.length === 0 && <p className="mt-1.5 text-muted-foreground">Answered without any steps.</p>}
              {turn.error && <p className="mt-1.5 text-destructive">{turn.error}</p>}
            </li>
          ))}
        </ol>
      </Section>

      <Section title="Queries" note="Every query that was checked or run. A check has no rows or duration.">
        {trace.runs.length > 0 ? <Runs runs={trace.runs} /> : <p className="text-muted-foreground">No queries.</p>}
      </Section>

      <Section title="Messages" note="What Select AI sent to the model, and what came back.">
        <ul className="divide-y">
          {trace.messages.map((message) => (
            <li key={message.position}>
              <details>
                <summary className="cursor-pointer py-2 break-words">{messageLabel(message)}</summary>
                <pre className="mb-3 overflow-x-auto rounded-lg bg-muted p-3 font-mono text-xs break-words whitespace-pre-wrap">
                  {JSON.stringify(message.content, null, 2)}
                </pre>
              </details>
            </li>
          ))}
        </ul>
      </Section>
    </div>
  );
}

function Section({ title, note, children }: { title: string; note?: string; children: ReactNode }) {
  return (
    <section aria-label={title} className="rounded-2xl border bg-card p-4 text-sm shadow-sm sm:p-5">
      <h3 className="font-heading text-base font-semibold">{title}</h3>
      {note && <p className="text-muted-foreground">{note}</p>}
      <div className="mt-3">{children}</div>
    </section>
  );
}

function Runs({ runs }: { runs: TraceRun[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-md table-fixed">
        <thead className="text-left text-xs text-muted-foreground">
          <tr>
            <th scope="col" className="w-32 py-2 pr-3 font-medium">
              Status
            </th>
            <th scope="col" className="w-16 py-2 pr-3 font-medium">
              Rows
            </th>
            <th scope="col" className="w-20 py-2 pr-3 font-medium">
              Duration
            </th>
            <th scope="col" className="py-2 font-medium">
              Error
            </th>
          </tr>
        </thead>
        <tbody>
          {runs.map((run) => (
            <Fragment key={run.id}>
              <tr className="border-t align-top">
                <td className="py-2 pr-3">{run.status}</td>
                <td className="py-2 pr-3">{run.rows_returned?.toLocaleString() ?? "–"}</td>
                <td className="py-2 pr-3">{run.duration_s === null ? "–" : `${run.duration_s.toFixed(2)} s`}</td>
                <td className="py-2 break-words">{run.error ?? "–"}</td>
              </tr>
              <tr>
                <td colSpan={4} className="pb-4">
                  <div className="overflow-hidden rounded-lg bg-slate-900">
                    <SqlCode value={run.sql} />
                  </div>
                </td>
              </tr>
            </Fragment>
          ))}
        </tbody>
      </table>
    </div>
  );
}

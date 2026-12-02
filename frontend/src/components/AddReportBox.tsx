"use client";

import { useRouter } from "next/navigation";
import { useId, useState, type Ref } from "react";

import { PickSavedQueryDialog } from "@/components/PickSavedQueryDialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { apiFetch } from "@/lib/api";
import type { DashboardView } from "@/lib/types";
import { useSubmit } from "@/lib/useSubmit";

/** Asks a question for a new report. The answer page takes over, and comes back here with the report. */
export function AddReportBox({ dashboard, inputRef }: { dashboard: DashboardView; inputRef: Ref<HTMLInputElement> }) {
  const router = useRouter();
  const headingId = useId();
  const [question, setQuestion] = useState("");
  const { pending, error, submit } = useSubmit();

  function ask(event: React.FormEvent) {
    event.preventDefault();
    submit(async () => {
      const { id } = await apiFetch<{ id: string }>("/conversations", {
        method: "POST",
        body: JSON.stringify({ question: question.trim(), connection_id: dashboard.connection_id }),
      });
      // This page is kept while the answer page is open, so the box would still have the question on the way back.
      setQuestion("");
      router.push(`/c/${id}?pinTo=${dashboard.id}`);
    });
  }

  return (
    <section aria-labelledby={headingId} className="rounded-2xl border border-dashed bg-card/60 px-5 py-5 sm:px-6">
      <h2 id={headingId} className="font-medium">
        Add a report to this dashboard
      </h2>
      <p className="mt-0.5 text-sm text-muted-foreground">
        Ask a question. Select AI writes the query, picks a chart, and adds it here as a new report.
      </p>
      <div className="mt-3 flex flex-wrap gap-3">
        <form onSubmit={ask} className="flex min-w-0 flex-1 basis-80 gap-3 max-sm:flex-wrap">
          <Input
            ref={inputRef}
            aria-label="Question for the new report"
            value={question}
            maxLength={2000}
            autoComplete="off"
            placeholder="e.g. Energy use per tonne by mill, last 30 days"
            onChange={(event) => setQuestion(event.target.value)}
            className="h-10 bg-card"
          />
          <Button type="submit" className="h-10 px-4" disabled={pending || !question.trim()}>
            Add report
          </Button>
        </form>
        <PickSavedQueryDialog dashboard={dashboard} />
      </div>
      {error && (
        <p role="alert" className="mt-3 text-sm text-destructive">
          {error}
        </p>
      )}
    </section>
  );
}

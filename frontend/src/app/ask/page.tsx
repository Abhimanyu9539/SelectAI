"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { ShieldCheck } from "lucide-react";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";

import { ConnectedDatabases } from "@/components/ConnectedDatabases";
import { QuestionBox } from "@/components/QuestionBox";
import { SuggestedQuestions } from "@/components/SuggestedQuestions";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { apiFetch } from "@/lib/api";
import type { Connection } from "@/lib/types";

export default function AskPage() {
  const router = useRouter();
  const connections = useQuery({
    queryKey: ["connections"],
    queryFn: () => apiFetch<Connection[]>("/connections"),
  });
  const [picked, setPicked] = useState<string | null>(null);

  const list = connections.data ?? [];
  const connectionId = picked ?? list[0]?.id ?? null;
  const current = list.find((c) => c.id === connectionId);

  const ask = useMutation({
    mutationFn: (question: string) =>
      apiFetch<{ id: string }>("/conversations", {
        method: "POST",
        body: JSON.stringify({ question, connection_id: connectionId }),
      }),
    onSuccess: ({ id }) => router.push(`/c/${id}`),
  });
  // Stays busy after success too, until the answer page opens.
  const busy = ask.isPending || ask.isSuccess;
  const asking = useRef(false);

  function askOnce(question: string) {
    // A double click sends both clicks before the disabled button renders, so check synchronously:
    // otherwise one double click starts two conversations.
    if (asking.current) {
      return;
    }
    asking.current = true;
    ask.mutate(question, {
      onError: () => {
        asking.current = false;
      },
    });
  }

  return (
    <main>
      {/* The top bar's navy runs on behind the heading, and the question box sits across its edge. */}
      <div className="bg-slate-900 pt-10 pb-28 sm:pt-14">
        <div className="mx-auto max-w-4xl px-6">
          <h1 className="max-w-[22ch] font-heading text-4xl font-semibold tracking-tight text-balance text-white sm:text-5xl">
            What do you want to know from your data?
          </h1>
          <p className="mt-4 max-w-2xl text-lg text-slate-300">
            Ask in plain English. Select AI writes the SQL, runs it read-only on your database and
            answers with a table and a chart.
          </p>
        </div>
      </div>

      <div className="mx-auto -mt-18 max-w-4xl px-6 pb-14">
        <QuestionBox
          connections={list}
          connectionId={connectionId}
          onConnectionChange={setPicked}
          onAsk={askOnce}
          pending={busy}
        />
        {ask.error && (
          <Alert variant="destructive" className="mt-3">
            <AlertDescription>{ask.error.message}</AlertDescription>
          </Alert>
        )}

        {current && (
          <SuggestedQuestions
            suggestions={current.suggestions}
            onPick={askOnce}
            disabled={busy}
          />
        )}

        {connections.isPending && <LoadingCards />}
        {connections.error && (
          <Alert variant="destructive" className="mt-10">
            <AlertDescription>Couldn&apos;t load your databases: {connections.error.message}</AlertDescription>
          </Alert>
        )}
        {connections.data && <ConnectedDatabases connections={connections.data} />}

        <p className="mt-10 flex items-center gap-2 text-sm text-muted-foreground">
          <ShieldCheck aria-hidden className="size-4 shrink-0" />
          Read-only access. Select AI only runs SELECT queries, so it can&apos;t change your data.
        </p>
      </div>
    </main>
  );
}

/** Empty cards where the suggested questions will be, so the page doesn't jump when they arrive. */
function LoadingCards() {
  return (
    <div role="status" className="mt-10 grid gap-3 pt-8 sm:grid-cols-2">
      <span className="sr-only">Loading your databases…</span>
      {[1, 2, 3, 4].map((card) => (
        <div key={card} className="h-20 rounded-xl border bg-card motion-safe:animate-pulse" />
      ))}
    </div>
  );
}

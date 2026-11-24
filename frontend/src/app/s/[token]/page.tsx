"use client";

import { useQuery } from "@tanstack/react-query";
import { Database } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Suspense } from "react";

import { ChartView } from "@/components/ChartView";
import { ExportCsvButton } from "@/components/ExportCsvButton";
import { LogoMark } from "@/components/LogoMark";
import { ResultTable } from "@/components/ResultTable";
import { SqlPanel } from "@/components/SqlPanel";
import { apiFetch, useResult, type ResultUrl } from "@/lib/api";
import { kpiShowsWholeResult } from "@/lib/chart";
import { chartOrDefault } from "@/lib/chartSettings";
import type { SharedConversation, SharedTurn } from "@/lib/types";

export default function SharedPage() {
  // The token is only known per request, so the page shell prerenders this fallback.
  return (
    <Suspense fallback={<Loading />}>
      <Shared />
    </Suspense>
  );
}

function Loading() {
  return <p className="px-6 py-10 text-muted-foreground">Loading the shared answer…</p>;
}

/** Someone else's conversation, to read only. */
function Shared() {
  const { token } = useParams<{ token: string }>();
  const shared = useQuery({
    queryKey: ["shared", token],
    queryFn: () => apiFetch<SharedConversation>(`/shared/${token}`),
  });

  if (shared.isPending) {
    return <Loading />;
  }
  if (shared.error) {
    return (
      <main className="mx-auto w-full max-w-3xl px-6 py-14">
        <h1 className="font-heading text-2xl font-semibold">This shared answer can&apos;t be opened</h1>
        <p className="mt-2 text-muted-foreground">{shared.error.message}</p>
        <Link href="/ask" className="mt-6 inline-block font-medium text-primary underline-offset-4 hover:underline">
          Ask a question
        </Link>
      </main>
    );
  }

  const { title, connection_name, owner_name, turns } = shared.data;
  return (
    <main>
      <div className="border-b bg-card">
        <div className="mx-auto flex max-w-4xl flex-wrap items-center justify-between gap-3 px-6 py-4">
          <div className="min-w-0">
            <h1 className="truncate font-heading text-xl font-semibold">{title}</h1>
            <p className="text-sm text-muted-foreground">Shared by {owner_name}</p>
          </div>
          <span className="flex items-center gap-2 rounded-full bg-primary/10 px-3 py-1.5 text-sm font-medium text-primary">
            <Database aria-hidden className="size-4" />
            {connection_name} · read-only
          </span>
        </div>
      </div>
      <div className="mx-auto max-w-4xl space-y-8 px-6 py-8">
        {turns.map((turn) => (
          <Turn key={turn.turn} turn={turn} token={token} ownerName={owner_name} />
        ))}
      </div>
    </main>
  );
}

function Turn({ turn, token, ownerName }: { turn: SharedTurn; token: string; ownerName: string }) {
  return (
    <section className="space-y-3">
      <p className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-md bg-primary px-4 py-2 whitespace-pre-wrap text-primary-foreground">
        {turn.question}
      </p>
      <p className="flex items-center gap-2 text-sm font-medium">
        <LogoMark className="size-6 rounded-md text-[10px]" />
        Select AI
      </p>
      <div className="space-y-4 rounded-xl border bg-card p-4">
        <p className="leading-7 whitespace-pre-wrap">{turn.answer}</p>
        {turn.sql_edited && (
          <p className="text-sm text-muted-foreground">
            {ownerName} edited the SQL after this answer was written, so the text may not match the chart and table.
          </p>
        )}
        {turn.result_id && <Result token={token} resultId={turn.result_id} turn={turn} />}
        {/* Only admins get the SQL. */}
        <SqlPanel query={turn.query} engine="" title={turn.sql_edited ? "Edited SQL" : undefined} />
      </div>
    </section>
  );
}

/** The answer's chart, rows and CSV download, all read through the link. */
function Result({ token, resultId, turn }: { token: string; resultId: string; turn: SharedTurn }) {
  const resultUrl: ResultUrl = (format) => `/shared/${token}/results/${resultId}?format=${format}`;
  const { data } = useResult(resultId, resultUrl);
  // Edited SQL can return other columns than Select AI's chart names.
  const chart = data && turn.sql_edited ? chartOrDefault(turn.chart, data.columns) : turn.chart;
  return (
    <>
      {data && chart && <ChartView spec={chart} result={data} />}
      {!(data && kpiShowsWholeResult(chart, data)) && <ResultTable resultId={resultId} resultUrl={resultUrl} />}
      {data && <ExportCsvButton resultId={resultId} resultUrl={resultUrl} />}
    </>
  );
}

"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Database, RotateCcw, SlidersHorizontal } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";

import { ChartSettingsPanel } from "@/components/ChartSettingsPanel";
import { ChartView } from "@/components/ChartView";
import { ClarifyCard } from "@/components/ClarifyCard";
import { ExportCsvButton } from "@/components/ExportCsvButton";
import { FollowUpBox } from "@/components/FollowUpBox";
import { GoAheadCard } from "@/components/GoAheadCard";
import { LogoMark } from "@/components/LogoMark";
import { Guardrails, QueryDetails, TablesUsed } from "@/components/QueryDetails";
import { ResultTable } from "@/components/ResultTable";
import { SaveQueryButton } from "@/components/SaveQueryButton";
import { ShareDialog } from "@/components/ShareDialog";
import { SqlPanel } from "@/components/SqlPanel";
import { StepChips } from "@/components/StepChips";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { ApiError, apiFetch, useResult } from "@/lib/api";
import type { TurnView } from "@/lib/events";
import { kpiShowsWholeResult } from "@/lib/chart";
import { defaultSpecFor } from "@/lib/chartSettings";
import { engineName } from "@/lib/format";
import { effectiveChart } from "@/lib/overrides";
import type { ChartSpec, Connection, ConversationDetail, ResultColumn } from "@/lib/types";
import { useConversationStream } from "@/lib/useConversationStream";
import { cn } from "@/lib/utils";

/** The chart open in the settings panel, with the changes that aren't saved yet. */
type EditedChart = { turn: number; spec: ChartSpec; columns: ResultColumn[] };

export default function ConversationPage() {
  // The id is only known per request, so the page shell prerenders this fallback.
  return (
    <Suspense fallback={<p className="px-6 py-10 text-muted-foreground">Loading the conversation…</p>}>
      <ConversationById />
    </Suspense>
  );
}

function ConversationById() {
  const { id } = useParams<{ id: string }>();
  // A fresh stream and view for each conversation.
  return <Conversation key={id} id={id} />;
}

function Conversation({ id }: { id: string }) {
  const detail = useQuery({
    queryKey: ["conversation", id],
    queryFn: () => apiFetch<ConversationDetail>(`/conversations/${id}`),
  });
  const connections = useQuery({
    queryKey: ["connections"],
    queryFn: () => apiFetch<Connection[]>("/connections"),
  });
  const { view, reconnect } = useConversationStream(id);
  const queryClient = useQueryClient();
  const [edited, setEdited] = useState<EditedChart | null>(null);

  const followUp = useMutation({
    mutationFn: (question: string) =>
      apiFetch(`/conversations/${id}/messages`, { method: "POST", body: JSON.stringify({ question }) }),
    onSuccess: reconnect,
  });
  // The number of turns when a follow-up was sent. It counts as sending until its turn shows up in the
  // stream, which is after the POST returns: a second click before then would only get a 409.
  const [sentAt, setSentAt] = useState<number | null>(null);
  const sending = sentAt === view.turns.length;

  // Like a chat: once the turn a send started shows up, scroll its question to the top of the screen.
  const lastTurnRef = useRef<HTMLDivElement>(null);
  const sentTurn = sentAt === null ? undefined : view.turns[sentAt]?.turn;
  useEffect(() => {
    if (sentTurn !== undefined) {
      lastTurnRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }, [sentTurn]);

  function send(question: string, onSent?: () => void) {
    if (sending) {
      return;
    }
    setSentAt(view.turns.length);
    followUp.mutate(question, { onSuccess: onSent, onError: () => setSentAt(null) });
  }

  async function saveChart(turn: number, spec: ChartSpec) {
    await apiFetch(`/conversations/${id}/turns/${turn}/chart`, { method: "PUT", body: JSON.stringify(spec) });
    await queryClient.invalidateQueries({ queryKey: ["conversation", id] });
  }

  async function resetChart({ turn, columns }: EditedChart, pick: ChartSpec | null) {
    await apiFetch(`/conversations/${id}/turns/${turn}/chart`, { method: "DELETE" });
    await queryClient.invalidateQueries({ queryKey: ["conversation", id] });
    setEdited(pick && { turn, columns, spec: pick });
  }

  if (detail.error instanceof ApiError && detail.error.status === 404) {
    return (
      <main className="mx-auto w-full max-w-3xl px-6 py-14">
        <h1 className="font-heading text-2xl font-semibold">This conversation isn&apos;t here</h1>
        <p className="mt-2 text-muted-foreground">It may have been deleted, or it belongs to someone else.</p>
        <Link href="/ask" className="mt-6 inline-block font-medium text-primary underline-offset-4 hover:underline">
          Ask a new question
        </Link>
      </main>
    );
  }

  const connectionId = detail.data?.connection_id;
  const connection = connections.data?.find((c) => c.id === connectionId);
  const database = connection?.name ?? connectionId ?? "";
  const engine = connection ? engineName(connection.engine) : "";
  // Only the first answer names a conversation; until the page reloads, take it from the stream.
  const title = detail.data?.title ?? view.turns[0]?.answer?.answer.title ?? "New conversation";
  const latest = view.turns.findLast((t) => t.answer);
  const lastTurn = view.turns.at(-1);
  const canSend = view.status === "answered" || view.status === "failed";
  const pick = view.turns.find((t) => t.turn === edited?.turn)?.answer?.answer.chart ?? null;

  return (
    // Fills the window under the 4rem top bar: the top bar and the title stay in sight, only the turns scroll.
    <main className="flex h-[calc(100dvh-4rem)] flex-col">
      <div className="border-b bg-card">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-6 py-4">
          <div className="min-w-0">
            <h1 className="truncate font-heading text-xl font-semibold">{title}</h1>
            <p className="text-sm text-muted-foreground">
              {view.turns.length} {view.turns.length === 1 ? "question" : "questions"}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            {database && (
              <span className="flex items-center gap-2 rounded-full bg-primary/10 px-3 py-1.5 text-sm font-medium text-primary">
                <Database aria-hidden className="size-4" />
                {[database, engine, "read-only"].filter(Boolean).join(" · ")}
              </span>
            )}
            {latest && <ShareDialog conversationId={id} />}
          </div>
        </div>
      </div>

      {/* relative: absolutely placed children (like a running step's sr-only label) stay inside this scroll
          area. Otherwise they stretch the window, which then scrolls the headers away. */}
      <div className="relative min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto grid max-w-6xl gap-8 px-6 pt-8 pb-8 lg:grid-cols-[minmax(0,1fr)_20rem] lg:pb-0">
          <div className="min-w-0 space-y-8">
            {view.turns.length === 0 && <p className="text-muted-foreground">Loading the conversation…</p>}
            {view.turns.map((turn) => {
              const last = turn === lastTurn;
              const editing = edited?.turn === turn.turn;
              // The latest turn fills the space between the title and the follow-up box, so its question can
              // reach the top before the answer is in.
              return (
                <div
                  key={turn.turn}
                  ref={last ? lastTurnRef : undefined}
                  className={last ? "min-h-[calc(100dvh-18rem)] scroll-mt-6 space-y-8" : undefined}
                >
                  <Turn
                    turn={turn}
                    chart={editing ? edited.spec : effectiveChart(turn.answer?.answer, detail.data?.overrides[turn.turn])}
                    settingsOpen={editing}
                    onSettings={(spec, columns) => setEdited(editing ? null : { turn: turn.turn, spec, columns })}
                    conversationId={id}
                    engine={engine}
                    reconnect={reconnect}
                    working={last && view.status === "running"}
                    onAskAgain={last && view.status === "failed" ? () => send(turn.question) : undefined}
                  />

                  {last && turn.answer && view.status === "answered" && turn.answer.answer.follow_ups.length > 0 && (
                    <section>
                      <h2 className="text-sm font-semibold text-muted-foreground">Ask next</h2>
                      <ul className="mt-2 flex flex-wrap gap-2">
                        {turn.answer.answer.follow_ups.map((question) => (
                          <li key={question}>
                            <button
                              type="button"
                              onClick={() => send(question)}
                              disabled={sending}
                              className="rounded-full border bg-card px-4 py-2 text-left text-sm text-primary transition-colors outline-none hover:border-primary/40 hover:bg-primary/5 focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/30 disabled:opacity-60"
                            >
                              {question}
                            </button>
                          </li>
                        ))}
                      </ul>
                    </section>
                  )}
                </div>
              );
            })}

            {/* Stays at the bottom while the turns scroll behind it. */}
            <div className="sticky bottom-0 bg-background pt-2 pb-4">
              <FollowUpBox
                database={database}
                disabled={!canSend}
                pending={sending}
                error={followUp.error?.message ?? null}
                onSend={send}
              />
            </div>
          </div>

          {/* Stays in sight while the turns scroll. Never taller than the space under the title bar, or the
              end of the scroll would push it up; on a short screen it scrolls inside instead.
              On a narrow screen the chart settings are a sheet over the bottom half, so the chart stays in sight. */}
          <aside
            className={cn(
              "space-y-3 lg:sticky lg:top-8 lg:max-h-[calc(100dvh-13rem)] lg:self-start lg:overflow-y-auto",
              edited && "max-lg:fixed max-lg:inset-x-0 max-lg:bottom-0 max-lg:z-20 max-lg:max-h-[50dvh] max-lg:overflow-y-auto",
            )}
          >
            {edited ? (
              <ChartSettingsPanel
                key={edited.turn}
                spec={edited.spec}
                columns={edited.columns}
                pick={pick}
                // A follow-up changes the latest answer's chart, so an older answer's panel doesn't offer it.
                describe={
                  canSend && edited.turn === latest?.turn
                    ? {
                        pending: sending,
                        error: followUp.error?.message ?? null,
                        onSend: (question) => send(question, () => setEdited(null)),
                      }
                    : undefined
                }
                onChange={(spec) => setEdited({ ...edited, spec })}
                onSave={(spec) => saveChart(edited.turn, spec)}
                onReset={() => resetChart(edited, pick)}
                onClose={() => setEdited(null)}
              />
            ) : (
              <>
                {latest?.answer && (
                  <>
                    <QueryDetails database={database} engine={engine} query={latest.answer.query} steps={latest.steps.length} />
                    <TablesUsed tables={latest.answer.answer.tables_used} />
                  </>
                )}
                <Guardrails />
              </>
            )}
          </aside>
        </div>
      </div>
    </main>
  );
}

/** The chart, once the rows are in. The table below says if they're loading or have expired. */
function AnswerChart({ resultId, spec }: { resultId: string; spec: ChartSpec }) {
  const result = useResult(resultId);
  return result.data ? <ChartView spec={spec} result={result.data} /> : null;
}

/** Opens the chart's settings, once the rows are in. An answer without a chart starts from a default one. */
function ChartSettingsButton({
  resultId,
  chart,
  open,
  onClick,
}: {
  resultId: string;
  chart: ChartSpec | null;
  open: boolean;
  onClick: (spec: ChartSpec, columns: ResultColumn[]) => void;
}) {
  const result = useResult(resultId);
  if (!result.data || result.data.rows.length === 0) {
    return null;
  }
  const { columns } = result.data;
  const spec = chart ?? defaultSpecFor(columns);
  return spec ? (
    <Button variant="outline" aria-expanded={open} onClick={() => onClick(spec, columns)}>
      <SlidersHorizontal aria-hidden data-icon="inline-start" />
      Chart settings
    </Button>
  ) : null;
}

/** The rows as a table, unless the big number above is the only value. It still says if they're loading or expired. */
function AnswerTable({ resultId, chart }: { resultId: string; chart: ChartSpec | null }) {
  const result = useResult(resultId);
  return result.data && kpiShowsWholeResult(chart, result.data) ? null : <ResultTable resultId={resultId} />;
}

/** What can be done with an answer's rows, once they're in: an expired result has nothing to export or save. */
function AnswerActions({ resultId, conversationId, turn }: { resultId: string; conversationId: string; turn: number }) {
  const result = useResult(resultId);
  return result.data ? (
    <div className="flex flex-wrap gap-2 border-t pt-4">
      <ExportCsvButton resultId={resultId} />
      <SaveQueryButton conversationId={conversationId} turn={turn} />
    </div>
  ) : null;
}

function Turn({
  turn,
  chart,
  settingsOpen,
  onSettings,
  conversationId,
  engine,
  reconnect,
  working,
  onAskAgain,
}: {
  turn: TurnView;
  /** The chart to show: with the open panel's changes, or as saved, or as Select AI picked it. */
  chart: ChartSpec | null;
  settingsOpen: boolean;
  onSettings: (spec: ChartSpec, columns: ResultColumn[]) => void;
  conversationId: string;
  engine: string;
  reconnect: () => void;
  working: boolean;
  onAskAgain?: () => void;
}) {
  return (
    <section className="space-y-3">
      <p className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-md bg-primary px-4 py-2 whitespace-pre-wrap text-primary-foreground">
        {turn.question}
      </p>
      <p className="flex items-center gap-2 text-sm font-medium">
        <LogoMark className="size-6 rounded-md text-[10px]" />
        Select AI
        {turn.clarify && <span className="font-normal text-muted-foreground">needs one detail</span>}
        {turn.approval && <span className="font-normal text-muted-foreground">waiting for your go-ahead</span>}
      </p>
      <div className="space-y-4 rounded-xl border bg-card p-4">
        <StepChips steps={turn.steps} working={working} />
        {turn.clarify && <ClarifyCard conversationId={conversationId} request={turn.clarify} reconnect={reconnect} />}
        {turn.approval && <GoAheadCard conversationId={conversationId} request={turn.approval} reconnect={reconnect} />}
        {turn.answerText && <p className="leading-7 whitespace-pre-wrap">{turn.answerText}</p>}
        {turn.answer?.result_id && chart && <AnswerChart resultId={turn.answer.result_id} spec={chart} />}
        {turn.answer?.result_id && (
          <ChartSettingsButton resultId={turn.answer.result_id} chart={chart} open={settingsOpen} onClick={onSettings} />
        )}
        {turn.answer?.result_id && <AnswerTable resultId={turn.answer.result_id} chart={chart} />}
        {turn.answer && <SqlPanel query={turn.answer.query} engine={engine} />}
        {turn.answer?.result_id && (
          <AnswerActions resultId={turn.answer.result_id} conversationId={conversationId} turn={turn.turn} />
        )}
        {turn.error && (
          <Alert variant="destructive">
            <AlertDescription className="flex flex-wrap items-center justify-between gap-3">
              {turn.error}
              {onAskAgain && (
                <Button variant="outline" size="sm" onClick={onAskAgain}>
                  <RotateCcw aria-hidden data-icon="inline-start" />
                  Ask again
                </Button>
              )}
            </AlertDescription>
          </Alert>
        )}
      </div>
    </section>
  );
}

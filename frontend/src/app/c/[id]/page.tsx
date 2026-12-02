"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Database, RotateCcw, Undo2 } from "lucide-react";
import Link from "next/link";
import { Suspense, use, useEffect, useRef, useState } from "react";

import { AnswerResult } from "@/components/AnswerResult";
import { AnswerSteps } from "@/components/AnswerSteps";
import { ChartSettingsPanel } from "@/components/ChartSettingsPanel";
import { ClarifyCard } from "@/components/ClarifyCard";
import { ExportCsvButton } from "@/components/ExportCsvButton";
import { FeedbackButtons } from "@/components/FeedbackButtons";
import { FollowUpBox } from "@/components/FollowUpBox";
import { GoAheadCard } from "@/components/GoAheadCard";
import { LogoMark } from "@/components/LogoMark";
import { PinDialog } from "@/components/PinDialog";
import { PinWhenReady } from "@/components/PinWhenReady";
import { Guardrails, QueryDetails, TablesUsed } from "@/components/QueryDetails";
import { SaveQueryButton } from "@/components/SaveQueryButton";
import { ShareDialog } from "@/components/ShareDialog";
import { SqlPanel } from "@/components/SqlPanel";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { ApiError, apiFetch, useResult } from "@/lib/api";
import type { TurnView } from "@/lib/events";
import { engineName } from "@/lib/format";
import { chartFor, effectiveResultId, isSqlEdited, type TurnOverride } from "@/lib/overrides";
import { defaultReportName, pinIntent, type PinIntent } from "@/lib/pinFlow";
import type { ChartSpec, Connection, ConversationDetail, Rating, ResultColumn } from "@/lib/types";
import { useConversationStream } from "@/lib/useConversationStream";
import { useSubmit } from "@/lib/useSubmit";
import { cn } from "@/lib/utils";

/** The chart open in the settings panel, with the changes that aren't saved yet. */
type EditedChart = { turn: number; spec: ChartSpec; columns: ResultColumn[] };

export default function ConversationPage({ params, searchParams }: PageProps<"/c/[id]">) {
  // The id is only known per request, so the page shell prerenders this fallback.
  return (
    <Suspense fallback={<p className="px-6 py-10 text-muted-foreground">Loading the conversation…</p>}>
      <ConversationById params={params} searchParams={searchParams} />
    </Suspense>
  );
}

function ConversationById({ params, searchParams }: PageProps<"/c/[id]">) {
  // Not useParams or useSearchParams: they follow the address bar, so the page would lose its id, and an edited query
  // still running, when the user goes elsewhere.
  const { id } = use(params);
  const intent = pinIntent(new URLSearchParams(use(searchParams) as Record<string, string>));
  // A fresh stream and view for each conversation.
  return <Conversation key={id} id={id} intent={intent} />;
}

function Conversation({ id, intent }: { id: string; intent: PinIntent | null }) {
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

  /** Shows a turn's new result, after its SQL was edited or put back. An open settings panel has the old columns. */
  async function showNewResult(turn: number) {
    setEdited((open) => (open?.turn === turn ? null : open));
    await queryClient.invalidateQueries({ queryKey: ["conversation", id] });
  }

  async function backToGeneratedSql(turn: number) {
    await apiFetch(`/conversations/${id}/turns/${turn}/result`, { method: "DELETE" });
    await showNewResult(turn);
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
  const pinTo = intent?.kind === "pin" ? intent.dashboardId : null;
  const canSend = view.status === "answered" || view.status === "failed";
  const overrides = detail.data?.overrides ?? {};
  // What Reset in the settings panel goes back to: the chart without the user's own.
  const editedAnswer = view.turns.find((t) => t.turn === edited?.turn)?.answer?.answer;
  const pick = edited && chartFor(editedAnswer, { ...overrides[edited.turn], chart: undefined }, edited.columns);

  return (
    // Fills the window under the 4rem top bar: the top bar and the title stay in sight, only the turns scroll.
    <main className="flex h-[calc(100dvh-4rem)] flex-col">
      <div className="border-b bg-card">
        <div className="mx-auto flex h-13 max-w-6xl items-center gap-3 px-6">
          <h1 className="truncate font-heading text-lg font-semibold">{title}</h1>
          <p className="shrink-0 text-sm text-muted-foreground max-sm:hidden">
            {view.turns.length} {view.turns.length === 1 ? "question" : "questions"}
          </p>
          <div className="ml-auto flex shrink-0 items-center gap-3">
            {database && (
              <span className="flex items-center gap-2 rounded-full bg-primary/10 px-3 py-1.5 text-sm font-medium text-primary">
                <Database aria-hidden className="size-4" />
                <span>
                  {database}
                  <span className="max-sm:hidden">{[engine, "read-only"].filter(Boolean).map((fact) => ` · ${fact}`)}</span>
                </span>
              </span>
            )}
            {latest && <ShareDialog conversationId={id} />}
          </div>
        </div>
      </div>
      {pinTo && <PinWhenReady dashboardId={pinTo} conversationId={id} status={view.status} turn={lastTurn} />}

      {/* relative: absolutely placed children (like a running step's sr-only label) stay inside this scroll
          area. Otherwise they stretch the window, which then scrolls the headers away.
          --turn is the space a turn has: the window less the top bar, the title, the padding and the follow-up box,
          and the note about pinning while there is one. */}
      <div
        className={cn(
          "relative min-h-0 flex-1 overflow-y-auto",
          pinTo ? "[--turn:calc(100dvh-16rem)]" : "[--turn:calc(100dvh-13.5rem)]",
        )}
      >
        <div className="mx-auto grid max-w-6xl gap-8 px-6 pt-5 pb-8 lg:grid-cols-[minmax(0,1fr)_20rem] lg:pb-0">
          <div className="min-w-0">
            <div className="space-y-8">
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
                    className={last ? "flex min-h-(--turn) scroll-mt-5 flex-col" : undefined}
                  >
                    <Turn
                      turn={turn}
                      override={overrides[turn.turn]}
                      rating={detail.data?.feedback[turn.turn]}
                      openChart={editing ? edited.spec : null}
                      onSettings={(spec, columns) => setEdited(editing ? null : { turn: turn.turn, spec, columns })}
                      conversationId={id}
                      connectionId={connectionId}
                      onRan={() => showNewResult(turn.turn)}
                      onBack={() => backToGeneratedSql(turn.turn)}
                      engine={engine}
                      reconnect={reconnect}
                      working={last && view.status === "running"}
                      onAskAgain={last && view.status === "failed" ? () => send(turn.question) : undefined}
                    />

                    {last && turn.answer && view.status === "answered" && turn.answer.answer.follow_ups.length > 0 && (
                      <section className="mt-auto pt-3">
                        <h2 className="sr-only">Ask next</h2>
                        {/* On a phone they are a row to swipe through. */}
                        <ul className="flex gap-2 max-sm:-mx-6 max-sm:overflow-x-auto max-sm:px-6 max-sm:py-1 max-sm:[scrollbar-width:none]">
                          {turn.answer.answer.follow_ups.map((question) => (
                            <li key={question} className="flex min-w-0 flex-1 max-sm:min-w-56">
                              <button
                                type="button"
                                onClick={() => send(question)}
                                disabled={sending}
                                title={question}
                                className="flex flex-1 items-center rounded-xl border bg-card px-3 py-2 text-left text-sm text-primary transition-colors outline-none hover:border-primary/40 hover:bg-primary/5 focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/30 disabled:opacity-60"
                              >
                                <span className="line-clamp-2">{question}</span>
                              </button>
                            </li>
                          ))}
                        </ul>
                      </section>
                    )}
                  </div>
                );
              })}
            </div>

            {/* Stays at the bottom while the turns scroll behind it. On a phone it covers the width of the row above. */}
            <div className="sticky bottom-0 z-10 bg-background pt-3 pb-4 max-sm:-mx-6 max-sm:px-6">
              <FollowUpBox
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
              "space-y-3 lg:sticky lg:top-5 lg:max-h-[calc(100dvh-9.75rem)] lg:self-start lg:overflow-y-auto",
              edited && "max-lg:fixed max-lg:inset-x-0 max-lg:bottom-0 max-lg:z-20 max-lg:max-h-[50dvh] max-lg:overflow-y-auto",
            )}
          >
            {edited ? (
              <ChartSettingsPanel
                key={edited.turn}
                spec={edited.spec}
                columns={edited.columns}
                pick={pick}
                // A follow-up changes the chart of Select AI's latest result, so the panel of an older answer, or of
                // edited SQL, doesn't offer it.
                describe={
                  canSend && edited.turn === latest?.turn && !isSqlEdited(overrides[edited.turn])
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
                    {/* The run's numbers and tables are those of Select AI's SQL, so they go once it is edited. */}
                    <QueryDetails
                      database={database}
                      engine={engine}
                      query={isSqlEdited(overrides[latest.turn]) ? null : latest.answer.query}
                      steps={latest.steps.length}
                    />
                    {!isSqlEdited(overrides[latest.turn]) && <TablesUsed tables={latest.answer.answer.tables_used} />}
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

/** Says that the answer's text and its result come from different SQL, with the way back. */
function SqlEditedNote({ onBack }: { onBack: () => Promise<void> }) {
  const { pending, error, submit } = useSubmit();
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-lg bg-muted px-3 py-2 text-sm">
      <p className="min-w-0 flex-1 basis-60">
        The answer text was written for Select AI&rsquo;s SQL; the table and chart show your edited SQL.
      </p>
      <Button variant="outline" disabled={pending} onClick={() => submit(onBack)}>
        <Undo2 aria-hidden data-icon="inline-start" />
        Back to Select AI&rsquo;s SQL
      </Button>
      {error && (
        <p role="alert" className="basis-full text-destructive">
          {error}
        </p>
      )}
    </div>
  );
}

/** What can be done with an answer's rows, once they're in: an expired result has nothing to export, save or pin. */
function AnswerActions({
  resultId,
  conversationId,
  connectionId,
  turn,
  override,
}: {
  resultId: string;
  conversationId: string;
  connectionId: string | undefined;
  turn: TurnView;
  override: TurnOverride | undefined;
}) {
  const { data } = useResult(resultId);
  return data ? (
    <>
      <ExportCsvButton resultId={resultId} quiet />
      <SaveQueryButton conversationId={conversationId} turn={turn.turn} />
      {connectionId && (
        <PinDialog
          quiet
          label="Pin to dashboard"
          source={{ conversation_id: conversationId, turn: turn.turn }}
          connectionId={connectionId}
          name={defaultReportName(chartFor(turn.answer?.answer, override, data.columns), turn.question)}
        />
      )}
    </>
  ) : null;
}

function Turn({
  turn,
  override,
  rating,
  openChart,
  onSettings,
  conversationId,
  connectionId,
  onRan,
  onBack,
  engine,
  reconnect,
  working,
  onAskAgain,
}: {
  turn: TurnView;
  /** What the user changed on this answer. */
  override: TurnOverride | undefined;
  rating: Rating | undefined;
  openChart: ChartSpec | null;
  onSettings: (spec: ChartSpec, columns: ResultColumn[]) => void;
  conversationId: string;
  /** Not known until the conversation is in. */
  connectionId: string | undefined;
  /** Edited SQL has a result for this turn. */
  onRan: () => Promise<void>;
  /** Back to Select AI's SQL. */
  onBack: () => Promise<void>;
  engine: string;
  reconnect: () => void;
  working: boolean;
  onAskAgain?: () => void;
}) {
  const sqlEdited = isSqlEdited(override);
  const resultId = effectiveResultId(turn.answer?.answer, override);
  const query = sqlEdited ? { sql: override?.sql } : (turn.answer?.query ?? null);
  return (
    // An answer with a chart or a long table takes the space a turn has, less the follow-up questions under it, and
    // its result panel takes what the text leaves. So the whole answer is in sight.
    <section className="flex flex-col gap-3 has-data-fill:min-h-[min(var(--turn)-4.5rem,44rem)]">
      <p className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-md bg-primary px-4 py-2 whitespace-pre-wrap text-primary-foreground">
        {turn.question}
      </p>
      <div className="flex flex-1 gap-3">
        <LogoMark className="mt-2 size-7 shrink-0 rounded-md text-[11px] max-sm:hidden" />
        <div className="flex min-w-0 flex-1 flex-col rounded-xl border bg-card">
          <div className="space-y-3 px-4 py-3">
            <p className={turn.clarify || turn.approval ? "text-sm font-medium" : "sr-only"}>
              Select AI
              {turn.clarify && " needs one detail"}
              {turn.approval && " is waiting for your go-ahead"}
            </p>
            {/* A failed turn has its error where the answer would be. */}
            <AnswerSteps steps={turn.steps} working={working} answered={Boolean(turn.answerText || turn.error)} />
            {turn.clarify && <ClarifyCard conversationId={conversationId} request={turn.clarify} reconnect={reconnect} />}
            {turn.approval && <GoAheadCard conversationId={conversationId} request={turn.approval} reconnect={reconnect} />}
            {turn.answerText && <p className="whitespace-pre-wrap">{turn.answerText}</p>}
            {sqlEdited && <SqlEditedNote onBack={onBack} />}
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
          {turn.answer && resultId && (
            <AnswerResult
              // Edited SQL has another result: it opens on its chart or rows.
              key={resultId}
              resultId={resultId}
              answer={turn.answer.answer}
              override={override}
              openChart={openChart}
              onSettings={onSettings}
              sql={
                query?.sql ? (
                  <SqlPanel
                    // Other SQL on the answer closes the editor.
                    key={query.sql}
                    inPanel
                    query={query}
                    engine={engine}
                    title={sqlEdited ? "Edited SQL" : undefined}
                    answer={connectionId ? { connectionId, conversationId, turn: turn.turn, onRan } : undefined}
                  />
                ) : null
              }
            />
          )}
          {turn.answer && (
            <div className="flex flex-wrap items-center border-t px-2 py-1.5">
              {/* A fresh one for each result: "Saved" and "Pinned" were about the one before. */}
              {resultId && (
                <AnswerActions
                  key={resultId}
                  resultId={resultId}
                  conversationId={conversationId}
                  connectionId={connectionId}
                  turn={turn}
                  override={override}
                />
              )}
              <FeedbackButtons conversationId={conversationId} turn={turn.turn} rating={rating} />
            </div>
          )}
        </div>
      </div>
    </section>
  );
}

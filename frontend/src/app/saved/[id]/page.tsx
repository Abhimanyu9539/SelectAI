"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Database, LoaderCircle, Play, SlidersHorizontal, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Suspense, use, useState } from "react";

import { ApprovalPrompt } from "@/components/ApprovalPrompt";
import { ChartSettingsPanel } from "@/components/ChartSettingsPanel";
import { ChartView } from "@/components/ChartView";
import { DeleteSavedQueryDialog } from "@/components/DeleteSavedQueryDialog";
import { ExportCsvButton } from "@/components/ExportCsvButton";
import { PinDialog } from "@/components/PinDialog";
import { PromoteButton } from "@/components/PromoteButton";
import { Guardrails } from "@/components/QueryDetails";
import { ResultTable } from "@/components/ResultTable";
import { SqlPanel } from "@/components/SqlPanel";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { apiFetch, useResult } from "@/lib/api";
import { kpiShowsWholeResult } from "@/lib/chart";
import { chartOrDefault } from "@/lib/chartSettings";
import { engineName } from "@/lib/format";
import { defaultReportName } from "@/lib/pinFlow";
import type { ChartSpec, Connection, ResultColumn, SavedQuery } from "@/lib/types";
import { useDirectRun } from "@/lib/useDirectRun";
import { useSubmit } from "@/lib/useSubmit";
import { cn } from "@/lib/utils";

/** The chart open in the settings panel, with the changes that aren't saved yet. */
type EditedChart = { spec: ChartSpec; columns: ResultColumn[] };

export default function SavedQueryPage({ params }: PageProps<"/saved/[id]">) {
  // The id is only known per request, so the page shell prerenders this fallback.
  return (
    <Suspense fallback={<Loading />}>
      <SavedQueryById params={params} />
    </Suspense>
  );
}

function Loading() {
  return <p className="px-6 py-10 text-muted-foreground">Loading the saved query…</p>;
}

function SavedQueryById({ params }: Pick<PageProps<"/saved/[id]">, "params">) {
  // Not useParams: it follows the address bar, so the page would lose its id, and its run, when the user goes elsewhere.
  const { id } = use(params);
  const saved = useQuery({
    queryKey: ["saved-query", id],
    queryFn: () => apiFetch<SavedQuery>(`/saved-queries/${id}`),
  });

  if (saved.isPending) {
    return <Loading />;
  }
  if (saved.isError) {
    return (
      <main className="mx-auto w-full max-w-3xl px-6 py-14">
        <h1 className="font-heading text-2xl font-semibold">This saved query can&apos;t be opened</h1>
        <p className="mt-2 text-muted-foreground">{saved.error.message}</p>
        <Link href="/saved" className="mt-6 inline-block font-medium text-primary underline-offset-4 hover:underline">
          See your saved queries
        </Link>
      </main>
    );
  }
  // A fresh run and panel for each saved query.
  return <Opened key={id} saved={saved.data} />;
}

function Opened({ saved }: { saved: SavedQuery }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const connections = useQuery({
    queryKey: ["connections"],
    queryFn: () => apiFetch<Connection[]>("/connections"),
  });
  const path = `/saved-queries/${saved.id}`;
  const { phase, view, run, approve, reset } = useDirectRun({ runUrl: `${path}/run`, approveUrl: `${path}/approve` });
  const [edited, setEdited] = useState<EditedChart | null>(null);
  const [deleting, setDeleting] = useState(false);

  const connection = connections.data?.find((c) => c.id === saved.connection_id);
  const engine = connection ? engineName(connection.engine) : "";

  async function change(fields: Partial<Pick<SavedQuery, "question" | "sql" | "chart_spec">>) {
    const changed = await apiFetch<SavedQuery>(path, { method: "PATCH", body: JSON.stringify(fields) });
    queryClient.setQueryData(["saved-query", saved.id], changed);
    await queryClient.invalidateQueries({ queryKey: ["saved-queries"] });
  }

  async function saveSql(sql: string) {
    await change({ sql });
    // The result on screen came from the old SQL.
    setEdited(null);
    reset();
  }

  function runNow() {
    setEdited(null);
    run();
  }

  return (
    <main>
      <div className="border-b bg-card">
        <div className="mx-auto max-w-6xl space-y-3 px-6 py-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <Link
              href="/saved"
              className="flex items-center gap-1.5 text-sm font-medium text-primary underline-offset-4 hover:underline"
            >
              <ArrowLeft aria-hidden className="size-4" />
              Saved queries
            </Link>
            <span className="flex items-center gap-2 rounded-full bg-primary/10 px-3 py-1.5 text-sm font-medium text-primary">
              <Database aria-hidden className="size-4" />
              {[connection?.name ?? saved.connection_id, engine, "read-only"].filter(Boolean).join(" · ")}
            </span>
          </div>
          <h1 className="sr-only">{saved.question}</h1>
          <QuestionField question={saved.question} onSave={(question) => change({ question })} />
        </div>
      </div>

      <div className="mx-auto grid max-w-6xl gap-8 px-6 py-8 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="min-w-0 space-y-4">
          <div className="space-y-4 rounded-xl border bg-card p-4">
            <div className="flex flex-wrap items-center gap-3">
              <Button size="lg" className="px-4" disabled={phase === "running"} onClick={runNow}>
                {phase === "running" ? (
                  <LoaderCircle aria-hidden data-icon="inline-start" className="animate-spin motion-reduce:animate-none" />
                ) : (
                  <Play aria-hidden data-icon="inline-start" />
                )}
                Run
              </Button>
              <p role="status" className="text-sm text-muted-foreground">
                {phase === "idle" && "Reads the database as it is now."}
                {phase === "running" && "Running the query. A large one can take a few minutes."}
                {phase === "done" && view?.duration_s != null && `Ran in ${view.duration_s.toFixed(2)} s.`}
              </p>
            </div>
            {phase === "approval" && view?.approval && (
              <ApprovalPrompt approval={view.approval} onRun={approve} onCancel={reset} />
            )}
            {phase === "failed" && (
              <Alert variant="destructive">
                <AlertDescription>{view?.reason ?? "The query failed."}</AlertDescription>
              </Alert>
            )}
            {view?.result_id && (
              <Result
                resultId={view.result_id}
                savedChart={saved.chart_spec}
                edited={edited?.spec ?? null}
                onSettings={(spec, columns) => setEdited(edited ? null : { spec, columns })}
              />
            )}
          </div>

          <SqlPanel query={saved} engine={engine} title="SQL" onSave={saveSql} />

          <div className="flex flex-wrap items-center gap-3">
            <PinDialog
              label="Add to dashboard"
              source={{ saved_query_id: saved.id }}
              connectionId={saved.connection_id}
              name={defaultReportName(saved.chart_spec, saved.question)}
            />
            {/* Only admins get the SQL, and only they can promote. */}
            {saved.sql && (
              <PromoteButton
                url={`/verified-examples/from-saved-query/${saved.id}`}
                connectionId={saved.connection_id}
                start={{ question: saved.question, sql: saved.sql }}
              />
            )}
            <Button variant="destructive" onClick={() => setDeleting(true)}>
              <Trash2 aria-hidden data-icon="inline-start" />
              Delete saved query
            </Button>
          </div>
        </div>

        {/* As on the answer page: on a narrow screen the settings are a sheet over the bottom half. */}
        <aside
          className={cn(
            "lg:sticky lg:top-8 lg:max-h-[calc(100dvh-4rem)] lg:self-start lg:overflow-y-auto",
            edited && "max-lg:fixed max-lg:inset-x-0 max-lg:bottom-0 max-lg:z-20 max-lg:max-h-[50dvh] max-lg:overflow-y-auto",
          )}
        >
          {edited ? (
            <ChartSettingsPanel
              spec={edited.spec}
              columns={edited.columns}
              pick={null}
              onChange={(spec) => setEdited({ ...edited, spec })}
              onSave={(chart_spec) => change({ chart_spec })}
              onClose={() => setEdited(null)}
            />
          ) : (
            <Guardrails />
          )}
        </aside>
      </div>

      <DeleteSavedQueryDialog
        saved={deleting ? saved : null}
        onClose={() => setDeleting(false)}
        onDeleted={() => {
          setDeleting(false);
          router.push("/saved");
        }}
      />
    </main>
  );
}

/** The question, saved when the user leaves the field or presses Enter. An empty one goes back to what it was. */
function QuestionField({ question, onSave }: { question: string; onSave: (question: string) => Promise<void> }) {
  const [text, setText] = useState(question);
  const [saved, setSaved] = useState(false);
  const { error, submit } = useSubmit();

  function save() {
    const next = text.trim();
    setText(next || question);
    if (next && next !== question) {
      submit(async () => {
        await onSave(next);
        setSaved(true);
      });
    }
  }

  return (
    <div>
      <Textarea
        aria-label="Question"
        value={text}
        rows={1}
        maxLength={2000}
        onChange={(event) => {
          setText(event.target.value);
          setSaved(false);
        }}
        onBlur={save}
        onKeyDown={(event) => {
          if (event.key === "Enter") {
            event.preventDefault();
            event.currentTarget.blur();
          }
        }}
        className="min-h-0 resize-none font-heading text-xl font-semibold md:text-xl"
      />
      {error && (
        <p role="alert" className="mt-1.5 text-sm text-destructive">
          {error}
        </p>
      )}
      {saved && (
        <p role="status" className="mt-1.5 text-sm text-emerald-700">
          Saved.
        </p>
      )}
    </div>
  );
}

/** The run's chart, its settings button, the rows and the CSV download. */
function Result({
  resultId,
  savedChart,
  edited,
  onSettings,
}: {
  resultId: string;
  savedChart: ChartSpec | null;
  /** The chart with the open panel's changes, or null while the panel is closed. */
  edited: ChartSpec | null;
  onSettings: (spec: ChartSpec, columns: ResultColumn[]) => void;
}) {
  const { data } = useResult(resultId);
  const spec = data ? (edited ?? chartOrDefault(savedChart, data.columns)) : null;
  return (
    <>
      {data && spec && <ChartView spec={spec} result={data} />}
      {data && spec && data.rows.length > 0 && (
        <Button variant="outline" aria-expanded={edited !== null} onClick={() => onSettings(spec, data.columns)}>
          <SlidersHorizontal aria-hidden data-icon="inline-start" />
          Chart settings
        </Button>
      )}
      {!(data && kpiShowsWholeResult(spec, data)) && <ResultTable resultId={resultId} />}
      {data && (
        <div className="border-t pt-4">
          <ExportCsvButton resultId={resultId} />
        </div>
      )}
    </>
  );
}

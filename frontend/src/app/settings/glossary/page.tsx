"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { useState } from "react";

import { ConnectionSection } from "@/components/ConnectionSection";
import { DeleteDialog } from "@/components/DeleteDialog";
import { SqlField } from "@/components/SqlField";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { withChosen } from "@/lib/access";
import { apiFetch } from "@/lib/api";
import { columnsIn, withoutTable } from "@/lib/glossary";
import type { GlossaryMeaning, GlossaryTerm, SchemaTable } from "@/lib/types";
import { useSubmit } from "@/lib/useSubmit";

/** A meaning with its term, as the form has it. A new one has no id yet. */
type Draft = Omit<GlossaryMeaning, "id"> & { id: number | null; term: string };

const NEW: Draft = { id: null, term: "", label: "", detail: "", tables: [], columns: [], sql_snippet: null };

export default function GlossaryPage() {
  return (
    <ConnectionSection
      title="Glossary"
      description="What your terms mean. If one has several meanings, Select AI asks which."
    >
      {(connectionId) => <Terms connectionId={connectionId} />}
    </ConnectionSection>
  );
}

function Terms({ connectionId }: { connectionId: string }) {
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState<Draft | null>(null);
  const [deleting, setDeleting] = useState<Draft | null>(null);
  const terms = useQuery({
    queryKey: ["glossary", connectionId],
    queryFn: () => apiFetch<GlossaryTerm[]>(`/glossary?connection_id=${encodeURIComponent(connectionId)}`),
  });
  const schema = useQuery({
    queryKey: ["schema", connectionId],
    queryFn: () => apiFetch<SchemaTable[]>(`/connections/${encodeURIComponent(connectionId)}/schema`),
  });

  const error = terms.error ?? schema.error;
  if (error) {
    return (
      <Alert variant="destructive">
        <AlertDescription>{error.message}</AlertDescription>
      </Alert>
    );
  }
  if (!terms.data || !schema.data) {
    return <p className="text-muted-foreground">Loading the terms…</p>;
  }

  const refresh = () => queryClient.invalidateQueries({ queryKey: ["glossary", connectionId] });

  return (
    <>
      <Button size="lg" onClick={() => setEditing(NEW)}>
        <Plus aria-hidden data-icon="inline-start" />
        Add meaning
      </Button>

      {terms.data.length === 0 ? (
        <div className="mt-4 rounded-2xl border border-dashed bg-card px-6 py-12 text-center">
          <p className="font-medium">No terms yet</p>
          <p className="mt-1 text-sm text-muted-foreground">Add a word your team uses that isn&rsquo;t a table or column name.</p>
        </div>
      ) : (
        <ul aria-label="Terms" className="mt-4 space-y-4">
          {terms.data.map(({ term, meanings }) => (
            <li key={term} className="rounded-2xl border bg-card shadow-sm">
              <h3 className="px-5 pt-4 font-semibold break-words">{term}</h3>
              <ul aria-label={`Meanings of ${term}`} className="divide-y">
                {meanings.map((meaning) => (
                  <li key={meaning.id} className="flex items-start gap-4 px-5 py-4 text-sm">
                    <div className="min-w-0 flex-1 space-y-1 break-words">
                      <p className="font-medium">{meaning.label}</p>
                      {meaning.detail && <p className="text-muted-foreground">{meaning.detail}</p>}
                      <p className="font-mono text-xs">{[...meaning.tables, ...meaning.columns].join(", ")}</p>
                      {meaning.sql_snippet && (
                        <pre className="rounded-lg bg-muted p-2 font-mono text-xs whitespace-pre-wrap">{meaning.sql_snippet}</pre>
                      )}
                    </div>
                    <div className="flex shrink-0">
                      <Button
                        variant="ghost"
                        size="icon-lg"
                        aria-label={`Edit ${term}: ${meaning.label}`}
                        onClick={() => setEditing({ term, ...meaning })}
                      >
                        <Pencil />
                      </Button>
                      <Button
                        variant="ghost"
                        size="icon-lg"
                        aria-label={`Delete ${term}: ${meaning.label}`}
                        onClick={() => setDeleting({ term, ...meaning })}
                        className="hover:text-destructive"
                      >
                        <Trash2 />
                      </Button>
                    </div>
                  </li>
                ))}
              </ul>
            </li>
          ))}
        </ul>
      )}

      <Dialog open={editing !== null} onOpenChange={(open) => !open && setEditing(null)}>
        <DialogContent className="max-h-[calc(100dvh-2rem)] overflow-y-auto sm:max-w-2xl">
          {editing && (
            <MeaningForm
              connectionId={connectionId}
              start={editing}
              schema={schema.data}
              onSaved={async () => {
                await refresh();
                setEditing(null);
              }}
            />
          )}
        </DialogContent>
      </Dialog>
      <DeleteDialog
        url={deleting && `/glossary/${deleting.id}`}
        title="Delete this meaning?"
        onDeleted={refresh}
        onClose={() => setDeleting(null)}
      >
        &ldquo;{deleting?.label}&rdquo; will be deleted from &ldquo;{deleting?.term}&rdquo;. A term goes with its last meaning.
      </DeleteDialog>
    </>
  );
}

/** One meaning of a term. It stays open when the API refuses it, with the reason. */
function MeaningForm({
  connectionId,
  start,
  schema,
  onSaved,
}: {
  connectionId: string;
  start: Draft;
  schema: SchemaTable[];
  onSaved: () => Promise<void>;
}) {
  const [draft, setDraft] = useState(start);
  const { pending, error, submit } = useSubmit();
  const { id, term, label, detail, tables, columns, sql_snippet } = draft;
  const set = (fields: Partial<Draft>) => setDraft((latest) => ({ ...latest, ...fields }));

  function save(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    submit(async () => {
      await apiFetch(id === null ? "/glossary" : `/glossary/${id}`, {
        method: id === null ? "POST" : "PUT",
        body: JSON.stringify({
          connection_id: connectionId,
          term,
          meaning_label: label,
          detail,
          tables,
          columns,
          sql_snippet: sql_snippet?.trim() || null,
        }),
      });
      await onSaved();
    });
  }

  return (
    <form onSubmit={save} className="grid min-w-0 gap-4">
      <DialogHeader>
        <DialogTitle>{id === null ? "Add meaning" : "Edit meaning"}</DialogTitle>
        <DialogDescription>Use the same term again to give it another meaning.</DialogDescription>
      </DialogHeader>
      <div className="grid gap-4 sm:grid-cols-2">
        <label className="flex flex-col gap-1.5 font-medium">
          Term
          <Input value={term} onChange={(event) => set({ term: event.target.value })} placeholder="scrap" />
        </label>
        <label className="flex flex-col gap-1.5 font-medium">
          Label
          <Input value={label} onChange={(event) => set({ label: event.target.value })} placeholder="Coil scrap by weight" />
        </label>
      </div>
      <label className="flex flex-col gap-1.5 font-medium">
        Detail
        <Textarea value={detail} onChange={(event) => set({ detail: event.target.value })} />
        <span className="font-normal text-muted-foreground">What sets this meaning apart. Select AI uses it to ask which one.</span>
      </label>
      <fieldset>
        <legend className="font-medium">Tables (at least one)</legend>
        <div className="mt-2 grid gap-x-4 gap-y-1.5 sm:grid-cols-2">
          {withChosen(
            schema.map((table) => table.name),
            start.tables,
          ).map((table) => (
            <label key={table} className="flex items-center gap-2 font-mono text-xs">
              <input
                type="checkbox"
                checked={tables.includes(table)}
                onChange={(event) =>
                  set(
                    event.target.checked
                      ? { tables: [...tables, table] }
                      : { tables: tables.filter((name) => name !== table), columns: withoutTable(columns, table) },
                  )
                }
                className="size-4 accent-primary"
              />
              {table}
            </label>
          ))}
        </div>
      </fieldset>
      <div>
        <p aria-hidden className="mb-1.5 font-medium">
          Columns (optional)
        </p>
        <Select multiple value={columns} disabled={tables.length === 0} onValueChange={(names) => set({ columns: names })}>
          <SelectTrigger aria-label="Columns" className="w-full data-[size=default]:h-9">
            <SelectValue>
              {(names: string[]) =>
                names.length === 0 ? "None" : `${names.length} ${names.length === 1 ? "column" : "columns"}`
              }
            </SelectValue>
          </SelectTrigger>
          <SelectContent alignItemWithTrigger={false}>
            {columnsIn(schema, tables, columns).map((column) => (
              <SelectItem key={column} value={column} className="font-mono text-xs">
                {column}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        {columns.length > 0 && <p className="mt-1.5 font-mono text-xs break-words">{columns.join(", ")}</p>}
      </div>
      <SqlField label="SQL snippet (optional)" value={sql_snippet ?? ""} onChange={(sql) => set({ sql_snippet: sql })} />
      {error && (
        <p role="alert" className="break-words text-destructive">
          {error}
        </p>
      )}
      <DialogFooter>
        <DialogClose render={<Button variant="outline" />}>Cancel</DialogClose>
        <Button type="submit" disabled={pending || !term.trim() || !label.trim() || tables.length === 0}>
          Save meaning
        </Button>
      </DialogFooter>
    </form>
  );
}

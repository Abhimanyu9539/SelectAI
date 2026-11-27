"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { useState } from "react";

import { ConnectionSection } from "@/components/ConnectionSection";
import { DeleteDialog } from "@/components/DeleteDialog";
import { ExampleDialog, type ExampleText } from "@/components/ExampleDialog";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { apiFetch } from "@/lib/api";
import type { ManagedUser, VerifiedExample } from "@/lib/types";

const SOURCES: Record<VerifiedExample["source"], string> = {
  feedback: "Rated answer",
  saved_query: "Saved query",
  manual: "Added by hand",
};

export default function ExamplesPage() {
  return (
    <ConnectionSection
      title="Verified examples"
      description="Questions with SQL an admin approved. Select AI follows them on similar questions."
    >
      {(connectionId) => <Examples connectionId={connectionId} />}
    </ConnectionSection>
  );
}

function Examples({ connectionId }: { connectionId: string }) {
  const queryClient = useQueryClient();
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<VerifiedExample | null>(null);
  const [deleting, setDeleting] = useState<VerifiedExample | null>(null);
  const examples = useQuery({
    queryKey: ["examples", connectionId],
    queryFn: () => apiFetch<VerifiedExample[]>(`/verified-examples?connection_id=${encodeURIComponent(connectionId)}`),
  });
  const users = useQuery({ queryKey: ["users"], queryFn: () => apiFetch<ManagedUser[]>("/users") });

  const error = examples.error ?? users.error;
  if (error) {
    return (
      <Alert variant="destructive">
        <AlertDescription>{error.message}</AlertDescription>
      </Alert>
    );
  }
  if (!examples.data || !users.data) {
    return <p className="text-muted-foreground">Loading the examples…</p>;
  }

  const emails = new Map(users.data.map((user) => [user.id, user.email]));
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["examples", connectionId] });

  async function add(example: ExampleText) {
    await apiFetch("/verified-examples", {
      method: "POST",
      body: JSON.stringify({ connection_id: connectionId, ...example }),
    });
    await refresh();
  }

  async function change(id: number, example: ExampleText) {
    await apiFetch(`/verified-examples/${id}`, { method: "PUT", body: JSON.stringify(example) });
    await refresh();
  }

  return (
    <>
      <Button size="lg" onClick={() => setAdding(true)}>
        <Plus aria-hidden data-icon="inline-start" />
        Add example
      </Button>

      {examples.data.length === 0 ? (
        <div className="mt-4 rounded-2xl border border-dashed bg-card px-6 py-12 text-center">
          <p className="font-medium">No verified examples yet</p>
          <p className="mt-1 text-sm text-muted-foreground">
            Add one here, or promote a rated answer or one of your saved queries.
          </p>
        </div>
      ) : (
        <div className="mt-4 overflow-x-auto rounded-2xl border bg-card shadow-sm">
          <table className="w-full text-sm">
            <thead className="bg-muted/60 text-left text-xs text-muted-foreground">
              <tr>
                {["Question", "Tables", "Source", "Approved by"].map((heading) => (
                  <th key={heading} scope="col" className="px-4 py-2.5 font-medium whitespace-nowrap">
                    {heading}
                  </th>
                ))}
                <td />
              </tr>
            </thead>
            <tbody>
              {examples.data.map((example) => (
                <tr key={example.id} className="border-t align-top">
                  <td className="min-w-60 px-4 py-3 break-words">{example.question}</td>
                  <td className="px-4 py-3 font-mono text-xs leading-5">{example.tables.join(", ")}</td>
                  <td className="px-4 py-3 whitespace-nowrap">{SOURCES[example.source]}</td>
                  <td className="px-4 py-3">{emails.get(example.approved_by)}</td>
                  <td className="px-2 py-1.5 text-right whitespace-nowrap">
                    <Button
                      variant="ghost"
                      size="icon-lg"
                      aria-label={`Edit "${example.question}"`}
                      onClick={() => setEditing(example)}
                    >
                      <Pencil />
                    </Button>
                    <Button
                      variant="ghost"
                      size="icon-lg"
                      aria-label={`Delete "${example.question}"`}
                      onClick={() => setDeleting(example)}
                      className="hover:text-destructive"
                    >
                      <Trash2 />
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <ExampleDialog
        start={adding ? { question: "", sql: "" } : null}
        title="Add example"
        description="Select AI follows this SQL on similar questions, for everyone who can see its tables."
        onSave={add}
        onClose={() => setAdding(false)}
      />
      <ExampleDialog
        start={editing}
        title="Edit example"
        description="Saving it makes you the one who approved it."
        onSave={async (example) => {
          if (editing) {
            await change(editing.id, example);
          }
        }}
        onClose={() => setEditing(null)}
      />
      <DeleteDialog
        url={deleting && `/verified-examples/${deleting.id}`}
        title="Delete this example?"
        onDeleted={refresh}
        onClose={() => setDeleting(null)}
      >
        &ldquo;{deleting?.question}&rdquo; will be deleted. Select AI stops following it from the next question.
      </DeleteDialog>
    </>
  );
}

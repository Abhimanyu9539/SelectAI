"use client";

import { useQuery } from "@tanstack/react-query";
import { Bookmark, Database, Search, Trash2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { DeleteSavedQueryDialog } from "@/components/DeleteSavedQueryDialog";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { apiFetch } from "@/lib/api";
import { timeAgo } from "@/lib/format";
import type { Connection, SavedQuery } from "@/lib/types";
import { cn } from "@/lib/utils";

export default function SavedPage() {
  const [text, setText] = useState("");
  const [deleting, setDeleting] = useState<SavedQuery | null>(null);
  const connections = useQuery({
    queryKey: ["connections"],
    queryFn: () => apiFetch<Connection[]>("/connections"),
  });
  const saved = useQuery({
    queryKey: ["saved-queries"],
    queryFn: () => apiFetch<SavedQuery[]>("/saved-queries"),
  });

  const names = new Map(connections.data?.map((c) => [c.id, c.name]));
  const q = text.trim().toLowerCase();
  const list = (saved.data ?? []).filter((s) => s.question.toLowerCase().includes(q));

  return (
    <main className="mx-auto w-full max-w-5xl px-6 py-10 sm:py-14">
      <h1 className="font-heading text-4xl font-semibold tracking-tight">Saved queries</h1>
      <p className="mt-2 text-lg text-muted-foreground">
        Questions worth asking again. Open one and run it to get today&rsquo;s numbers.
      </p>

      <div className="relative mt-8">
        <Search
          aria-hidden
          className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground"
        />
        <Input
          type="search"
          aria-label="Filter your saved queries"
          placeholder="Filter by question"
          value={text}
          onChange={(event) => setText(event.target.value)}
          className="h-10 bg-card pl-9"
        />
      </div>

      <div className="mt-6">
        {saved.isPending ? (
          <p className="text-muted-foreground">Loading your saved queries…</p>
        ) : saved.isError ? (
          <Alert variant="destructive">
            <AlertDescription>{saved.error.message}</AlertDescription>
          </Alert>
        ) : list.length === 0 ? (
          <Empty filter={text.trim()} />
        ) : (
          <ul aria-label="Your saved queries" className="divide-y overflow-hidden rounded-2xl border bg-card shadow-sm">
            {list.map((query) => (
              <Row
                key={query.id}
                saved={query}
                database={names.get(query.connection_id) ?? query.connection_id}
                onDelete={() => setDeleting(query)}
              />
            ))}
          </ul>
        )}
      </div>

      <p className="mt-6 text-sm text-muted-foreground">Only you can see your saved queries.</p>

      <DeleteSavedQueryDialog saved={deleting} onClose={() => setDeleting(null)} onDeleted={() => setDeleting(null)} />
    </main>
  );
}

function Row({ saved, database, onDelete }: { saved: SavedQuery; database: string; onDelete: () => void }) {
  return (
    <li className="relative flex items-center gap-4 px-4 py-4 transition-colors hover:bg-muted/40 sm:px-5">
      <span className="hidden size-10 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary sm:flex">
        <Bookmark aria-hidden className="size-5" />
      </span>
      <div className="min-w-0 flex-1">
        {/* The link covers the whole row, so a click anywhere opens the query. */}
        <Link
          href={`/saved/${saved.id}`}
          className="line-clamp-2 font-medium break-words outline-none after:absolute after:inset-0 focus-visible:after:ring-2 focus-visible:after:ring-ring focus-visible:after:ring-inset"
        >
          {saved.question}
        </Link>
        <p className="mt-1.5 flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
          <Badge variant="outline" className="font-mono">
            <Database aria-hidden />
            {database}
          </Badge>
          <time dateTime={saved.updated_at} title={new Date(saved.updated_at).toLocaleString()}>
            Updated {timeAgo(saved.updated_at)}
          </time>
        </p>
      </div>
      <span aria-hidden className={cn(buttonVariants({ variant: "outline", size: "lg" }), "hidden px-4 sm:inline-flex")}>
        Open
      </span>
      <Button
        variant="ghost"
        size="icon-lg"
        aria-label={`Delete "${saved.question}"`}
        onClick={onDelete}
        className="relative text-muted-foreground hover:text-destructive"
      >
        <Trash2 />
      </Button>
    </li>
  );
}

function Empty({ filter }: { filter: string }) {
  return (
    <div className="rounded-2xl border border-dashed bg-card px-6 py-12 text-center">
      {filter ? (
        <>
          <p className="font-medium">No matches</p>
          <p className="mt-1 text-sm text-muted-foreground">None of your saved queries has &ldquo;{filter}&rdquo; in its question.</p>
        </>
      ) : (
        <>
          <p className="font-medium">No saved queries yet</p>
          <p className="mt-1 text-sm text-muted-foreground">Ask a question, then choose Save query under its answer.</p>
          <Link href="/ask" className="mt-4 inline-block font-medium text-primary underline-offset-4 hover:underline">
            Ask a question
          </Link>
        </>
      )}
    </div>
  );
}

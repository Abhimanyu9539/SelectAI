"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ChartColumn,
  CircleAlert,
  Clock,
  Database,
  LoaderCircle,
  type LucideIcon,
  MessageCircleQuestion,
  MessageSquareText,
  Plus,
  Search,
  Table2,
  Trash2,
} from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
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
import { ApiError, apiFetch } from "@/lib/api";
import { timeAgo } from "@/lib/format";
import type { Connection, ConversationStatus, ConversationSummary } from "@/lib/types";
import { cn } from "@/lib/utils";

/** Each select's value for "no filter". */
const ALL = "all";

const TYPES = [
  { value: ALL, label: "All types" },
  { value: "charts", label: "Charts" },
  { value: "tables", label: "Tables" },
  { value: "pinned", label: "Pinned" },
];

const STATUS: Record<ConversationStatus, { label: string; icon: LucideIcon; tone: string }> = {
  answered: { label: "Answered", icon: MessageSquareText, tone: "bg-primary/10 text-primary" },
  running: { label: "Running", icon: LoaderCircle, tone: "bg-primary/10 text-primary" },
  awaiting_clarification: { label: "Needs one detail", icon: MessageCircleQuestion, tone: "bg-amber-100 text-amber-800" },
  awaiting_approval: { label: "Waiting for your go-ahead", icon: Clock, tone: "bg-amber-100 text-amber-800" },
  failed: { label: "Failed", icon: CircleAlert, tone: "bg-destructive/10 text-destructive" },
};

const KIND = {
  chart: { label: "Chart", icon: ChartColumn },
  table: { label: "Table", icon: Table2 },
};

export default function HistoryPage() {
  const [text, setText] = useState("");
  const [q, setQ] = useState("");
  const [connectionId, setConnectionId] = useState(ALL);
  const [type, setType] = useState(ALL);
  const [deleting, setDeleting] = useState<ConversationSummary | null>(null);

  // Search 300 ms after the last key, not on every key.
  useEffect(() => {
    const timer = setTimeout(() => setQ(text.trim()), 300);
    return () => clearTimeout(timer);
  }, [text]);

  const connections = useQuery({
    queryKey: ["connections"],
    queryFn: () => apiFetch<Connection[]>("/connections"),
  });
  const conversations = useQuery({
    queryKey: ["conversations", q, connectionId, type],
    queryFn: () => apiFetch<ConversationSummary[]>(`/conversations${listQuery(q, connectionId, type)}`),
    // Keep the last list on screen while the next search loads.
    placeholderData: keepPreviousData,
  });

  const names = new Map(connections.data?.map((c) => [c.id, c.name]));
  const items = [
    { value: ALL, label: "All databases" },
    ...(connections.data ?? []).map((c) => ({ value: c.id, label: c.name })),
  ];
  const list = conversations.data ?? [];

  return (
    <main className="mx-auto w-full max-w-5xl px-6 py-10 sm:py-14">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-heading text-4xl font-semibold tracking-tight">History</h1>
          <p className="mt-2 text-lg text-muted-foreground">
            Every question you have asked, with its answer. Open one to pick up where you left off.
          </p>
        </div>
        <Link href="/ask" className={cn(buttonVariants({ size: "lg" }), "h-10 px-4 text-base")}>
          <Plus aria-hidden data-icon="inline-start" />
          New question
        </Link>
      </div>

      <div className="mt-8 flex flex-col gap-3 sm:flex-row">
        <div className="relative flex-1">
          <Search
            aria-hidden
            className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground"
          />
          <Input
            type="search"
            aria-label="Search your history"
            placeholder="Search your questions and answers"
            value={text}
            onChange={(event) => setText(event.target.value)}
            className="h-10 bg-card pl-9"
          />
        </div>
        <Select items={items} value={connectionId} onValueChange={(id) => id && setConnectionId(id)}>
          <SelectTrigger aria-label="Database" className="h-10 w-full bg-card px-3 data-[size=default]:h-10 sm:w-52">
            <Database aria-hidden className="text-muted-foreground" />
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {items.map((item) => (
              <SelectItem key={item.value} value={item.value}>
                {item.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Select items={TYPES} value={type} onValueChange={(value) => value && setType(value)}>
          <SelectTrigger aria-label="Type" className="h-10 w-full bg-card px-3 data-[size=default]:h-10 sm:w-36">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {TYPES.map((item) => (
              <SelectItem key={item.value} value={item.value}>
                {item.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      <div className="mt-6">
        {conversations.isPending ? (
          <p className="text-muted-foreground">Loading your history…</p>
        ) : conversations.isError ? (
          <Alert variant="destructive">
            <AlertDescription>{conversations.error.message}</AlertDescription>
          </Alert>
        ) : list.length === 0 ? (
          <Empty q={q} connectionId={connectionId} type={type} />
        ) : (
          <ul
            aria-label="Your conversations"
            aria-busy={conversations.isFetching}
            className="divide-y overflow-hidden rounded-2xl border bg-card shadow-sm"
          >
            {list.map((conversation) => (
              <Row
                key={conversation.id}
                conversation={conversation}
                database={names.get(conversation.connection_id) ?? conversation.connection_id}
                onDelete={() => setDeleting(conversation)}
              />
            ))}
          </ul>
        )}
      </div>

      <p className="mt-6 text-sm text-muted-foreground">Only you can see your history.</p>

      <DeleteDialog conversation={deleting} onClose={() => setDeleting(null)} />
    </main>
  );
}

/** "?q=…&connection_id=…&type=…", leaving out what isn't set: an empty connection_id would match nothing. */
function listQuery(q: string, connectionId: string, type: string): string {
  const params = new URLSearchParams();
  if (q) {
    params.set("q", q);
  }
  if (connectionId !== ALL) {
    params.set("connection_id", connectionId);
  }
  if (type !== ALL) {
    params.set("type", type);
  }
  const query = params.toString();
  return query ? `?${query}` : "";
}

function Row({
  conversation,
  database,
  onDelete,
}: {
  conversation: ConversationSummary;
  database: string;
  onDelete: () => void;
}) {
  const status = STATUS[conversation.status];
  const kind = conversation.kind && KIND[conversation.kind];
  const Icon = conversation.status === "answered" && kind ? kind.icon : status.icon;
  const title = conversation.title ?? "New conversation";

  return (
    <li className="relative flex items-center gap-4 px-4 py-4 transition-colors hover:bg-muted/40 sm:px-5">
      <span className={cn("hidden size-10 shrink-0 items-center justify-center rounded-lg sm:flex", status.tone)}>
        <Icon aria-hidden className="size-5" />
      </span>
      <div className="min-w-0 flex-1">
        {/* The link covers the whole row, so a click anywhere opens the conversation. */}
        <Link
          href={`/c/${conversation.id}`}
          className="font-medium outline-none after:absolute after:inset-0 focus-visible:after:ring-2 focus-visible:after:ring-ring focus-visible:after:ring-inset"
        >
          {title}
        </Link>
        <p className="mt-1.5 flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
          <Badge variant="outline" className="font-mono">
            <Database aria-hidden />
            {database}
          </Badge>
          {kind && <Badge variant="outline">{kind.label}</Badge>}
          <Badge className={status.tone}>{status.label}</Badge>
          <time dateTime={conversation.updated_at} title={new Date(conversation.updated_at).toLocaleString()}>
            {timeAgo(conversation.updated_at)}
          </time>
        </p>
      </div>
      <span aria-hidden className={cn(buttonVariants({ variant: "outline", size: "lg" }), "hidden px-4 sm:inline-flex")}>
        Open
      </span>
      <Button
        variant="ghost"
        size="icon-lg"
        aria-label={`Delete "${title}"`}
        onClick={onDelete}
        className="relative text-muted-foreground hover:text-destructive"
      >
        <Trash2 />
      </Button>
    </li>
  );
}

function Empty({ q, connectionId, type }: { q: string; connectionId: string; type: string }) {
  const filtered = q !== "" || connectionId !== ALL || type !== ALL;
  return (
    <div className="rounded-2xl border border-dashed bg-card px-6 py-12 text-center">
      {filtered ? (
        <>
          <p className="font-medium">No matches</p>
          <p className="mt-1 text-sm text-muted-foreground">
            {type !== ALL
              ? "Nothing in your history matches these filters."
              : q
                ? `Nothing in your history matches "${q}".`
                : "You haven't asked anything on this database yet."}
          </p>
        </>
      ) : (
        <>
          <p className="font-medium">No questions yet</p>
          <p className="mt-1 text-sm text-muted-foreground">The questions you ask show up here.</p>
          <Link href="/ask" className="mt-4 inline-block font-medium text-primary underline-offset-4 hover:underline">
            Ask your first question
          </Link>
        </>
      )}
    </div>
  );
}

function DeleteDialog({ conversation, onClose }: { conversation: ConversationSummary | null; onClose: () => void }) {
  const queryClient = useQueryClient();
  // A double click sends both clicks before the disabled button renders, so check synchronously.
  const sending = useRef(false);
  const remove = useMutation({
    mutationFn: async (id: string) => {
      try {
        await apiFetch(`/conversations/${id}`, { method: "DELETE" });
      } catch (e) {
        // Already gone (deleted in another tab): that's what the user wanted.
        if (!(e instanceof ApiError && e.status === 404)) {
          throw e;
        }
      }
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["conversations"] });
      onClose();
    },
  });

  return (
    <Dialog
      open={conversation !== null}
      onOpenChange={(open) => {
        if (!open) {
          onClose();
          remove.reset();
        }
      }}
    >
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Delete this conversation?</DialogTitle>
          <DialogDescription>
            &ldquo;{conversation?.title ?? "New conversation"}&rdquo; and its answers will be deleted. This can&rsquo;t be
            undone.
          </DialogDescription>
        </DialogHeader>
        {remove.error && (
          <p role="alert" className="text-sm text-destructive">
            {remove.error.message}
          </p>
        )}
        <DialogFooter>
          <DialogClose render={<Button variant="outline" />}>Cancel</DialogClose>
          <Button
            variant="destructive"
            disabled={remove.isPending || conversation === null}
            onClick={() => {
              if (conversation === null || sending.current) {
                return;
              }
              sending.current = true;
              remove.mutate(conversation.id, {
                onSettled: () => {
                  sending.current = false;
                },
              });
            }}
          >
            {remove.isPending ? "Deleting…" : "Delete"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

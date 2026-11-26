"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { FeedbackMeta } from "@/components/FeedbackMeta";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { apiFetch } from "@/lib/api";
import type { Connection, Feedback } from "@/lib/types";

/** Either filter's value for "no filter". */
const ALL = "all";

type Choice = { value: string; label: string };

const RATINGS: Choice[] = [
  { value: "down", label: "Thumbs down" },
  { value: "up", label: "Thumbs up" },
  { value: ALL, label: "Any rating" },
];
const STATUSES: Choice[] = [
  { value: "open", label: "Open" },
  { value: "resolved", label: "Resolved" },
  { value: ALL, label: "Any status" },
];

export default function ReviewQueuePage() {
  const [rating, setRating] = useState("down");
  const [status, setStatus] = useState("open");
  const connections = useQuery({
    queryKey: ["connections"],
    queryFn: () => apiFetch<Connection[]>("/connections"),
  });
  const queue = useQuery({
    queryKey: ["feedback", rating, status],
    queryFn: () => apiFetch<Feedback[]>(`/feedback${filterQuery({ rating, status })}`),
    // Keep the last list on screen while the next one loads.
    placeholderData: keepPreviousData,
  });
  const names = new Map(connections.data?.map((c) => [c.id, c.name]));

  return (
    <section>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2 className="font-heading text-2xl font-semibold">Review queue</h2>
          <p className="mt-1 text-muted-foreground">Answers people rated. Open one to see how Select AI got there.</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Filter label="Rating" choices={RATINGS} value={rating} onChange={setRating} />
          <Filter label="Status" choices={STATUSES} value={status} onChange={setStatus} />
        </div>
      </div>

      <div className="mt-4">
        {queue.isPending ? (
          <p className="text-muted-foreground">Loading the review queue…</p>
        ) : queue.isError ? (
          <Alert variant="destructive">
            <AlertDescription>{queue.error.message}</AlertDescription>
          </Alert>
        ) : queue.data.length === 0 ? (
          <div className="rounded-2xl border border-dashed bg-card px-6 py-12 text-center">
            <p className="font-medium">Nothing to review</p>
            <p className="mt-1 text-sm text-muted-foreground">No rated answer matches these filters.</p>
          </div>
        ) : (
          <ul
            aria-label="Rated answers"
            aria-busy={queue.isFetching}
            className="divide-y overflow-hidden rounded-2xl border bg-card shadow-sm"
          >
            {queue.data.map((feedback) => (
              <li key={feedback.id} className="relative space-y-1.5 px-4 py-4 transition-colors hover:bg-muted/40 sm:px-5">
                {/* The link covers the whole row, so a click anywhere opens the feedback. */}
                <Link
                  href={`/settings/review/${feedback.id}`}
                  className="line-clamp-2 font-medium break-words outline-none after:absolute after:inset-0 focus-visible:after:ring-2 focus-visible:after:ring-ring focus-visible:after:ring-inset"
                >
                  {feedback.question}
                </Link>
                {feedback.comment && (
                  <p className="line-clamp-2 text-sm break-words">&ldquo;{feedback.comment}&rdquo;</p>
                )}
                <FeedbackMeta feedback={feedback} database={names.get(feedback.connection_id) ?? feedback.connection_id} />
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}

/** "?rating=down&status=open", leaving out a filter that is off. */
function filterQuery(filters: Record<string, string>): string {
  const query = new URLSearchParams(Object.entries(filters).filter(([, value]) => value !== ALL)).toString();
  return query && `?${query}`;
}

function Filter({
  label,
  choices,
  value,
  onChange,
}: {
  label: string;
  choices: Choice[];
  value: string;
  onChange: (value: string) => void;
}) {
  return (
    <Select items={choices} value={value} onValueChange={(next) => next && onChange(next)}>
      <SelectTrigger aria-label={label} className="w-36 bg-card data-[size=default]:h-9">
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        {choices.map((choice) => (
          <SelectItem key={choice.value} value={choice.value}>
            {choice.label}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

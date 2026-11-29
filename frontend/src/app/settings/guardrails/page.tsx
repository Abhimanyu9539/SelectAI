"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { apiFetch } from "@/lib/api";
import { duration } from "@/lib/format";
import type { Guardrails, ScanLimit } from "@/lib/types";
import { useSubmit } from "@/lib/useSubmit";

export default function GuardrailsPage() {
  const guardrails = useQuery({
    queryKey: ["guardrails"],
    queryFn: () => apiFetch<Guardrails>("/settings/guardrails"),
  });

  if (guardrails.isPending) {
    return <p className="text-muted-foreground">Loading the guardrails…</p>;
  }
  if (guardrails.isError) {
    return (
      <Alert variant="destructive">
        <AlertDescription>{guardrails.error.message}</AlertDescription>
      </Alert>
    );
  }

  const { fixed, connections } = guardrails.data;
  return (
    <div className="space-y-10">
      <section>
        <h2 className="font-heading text-2xl font-semibold">Guardrails</h2>
        <p className="mt-1 text-muted-foreground">These limits apply to every question and can&rsquo;t be changed here.</p>
        <dl className="mt-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
          {[
            { label: "Rows returned", value: fixed.row_cap.toLocaleString(), note: "at most" },
            { label: "Timeout", value: duration(fixed.normal_timeout_s), note: "for most queries" },
            { label: "Longer timeout", value: duration(fixed.approved_timeout_s), note: "for approved large queries" },
            { label: "Rows Claude sees", value: fixed.preview_rows, note: "at most" },
          ].map(({ label, value, note }) => (
            <div key={label} className="rounded-2xl border bg-card p-4 shadow-sm">
              <dt className="text-sm text-muted-foreground">{label}</dt>
              <dd className="mt-1 font-heading text-2xl font-semibold">{value}</dd>
              <dd className="mt-1 text-sm text-muted-foreground">{note}</dd>
            </div>
          ))}
        </dl>
      </section>

      <section>
        <h2 className="font-heading text-2xl font-semibold">My scan limit</h2>
        <p className="mt-1 text-muted-foreground">
          Select AI asks for your go-ahead before a query that would read more rows than this.
        </p>
        {connections.length === 0 ? (
          <p className="mt-4 rounded-2xl border bg-card px-5 py-4 text-muted-foreground">
            You don&rsquo;t have access to a database yet. Ask your admin to give you access.
          </p>
        ) : (
          <ul className="mt-4 divide-y rounded-2xl border bg-card shadow-sm">
            {connections.map((limit) => (
              <LimitRow key={limit.connection_id} limit={limit} />
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}

function LimitRow({ limit }: { limit: ScanLimit }) {
  const queryClient = useQueryClient();
  const { pending, error, submit } = useSubmit();
  const [text, setText] = useState(limit.my_limit === null ? "" : String(limit.my_limit));
  const [saved, setSaved] = useState(false);
  const inputId = `limit-${limit.connection_id}`;
  const errorId = `${inputId}-error`;

  /** null goes back to the default, which is the ceiling. */
  function save(scanLimit: number | null) {
    setSaved(false);
    return submit(async () => {
      const guardrails = await apiFetch<Guardrails>("/settings/guardrails", {
        method: "PUT",
        body: JSON.stringify({ connection_id: limit.connection_id, scan_limit: scanLimit }),
      });
      queryClient.setQueryData(["guardrails"], guardrails);
      setText(scanLimit === null ? "" : String(scanLimit));
      setSaved(true);
    });
  }

  return (
    <li className="px-5 py-4">
      <form
        onSubmit={(event) => {
          event.preventDefault();
          save(Number(text));
        }}
        className="flex flex-wrap items-start gap-3"
      >
        <div className="min-w-48 flex-1">
          <p className="font-mono font-medium">{limit.name}</p>
          <p className="mt-0.5 text-sm text-muted-foreground">
            Now {limit.effective.toLocaleString()} rows
            {limit.my_limit === null && ", the default"}
          </p>
        </div>
        <div className="flex w-full flex-col gap-1.5 text-sm sm:w-64">
          <label htmlFor={inputId} className="font-medium">
            My scan limit <span className="font-normal text-muted-foreground">(up to {limit.ceiling.toLocaleString()})</span>
          </label>
          <Input
            id={inputId}
            type="number"
            required
            value={text}
            placeholder={String(limit.ceiling)}
            onChange={(event) => {
              setText(event.target.value);
              setSaved(false);
            }}
            aria-invalid={error !== null}
            aria-describedby={error ? errorId : undefined}
            className="h-9"
          />
          {error && (
            <p id={errorId} role="alert" className="text-destructive">
              {error}
            </p>
          )}
          {saved && (
            <p role="status" className="text-emerald-700">
              Saved for your next question.
            </p>
          )}
        </div>
        {/* The margin lines the buttons up with the input, below its label. */}
        <Button type="submit" size="lg" disabled={pending} className="sm:mt-6.5">
          Save
        </Button>
        <Button
          type="button"
          size="lg"
          variant="outline"
          disabled={pending || limit.my_limit === null}
          onClick={() => save(null)}
          className="sm:mt-6.5"
        >
          Use the default
        </Button>
      </form>
    </li>
  );
}

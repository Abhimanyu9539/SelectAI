"use client";

import { Check, Copy } from "lucide-react";
import dynamic from "next/dynamic";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { useMe } from "@/lib/api";
import type { QueryDetails } from "@/lib/types";

// The editor loads only when an admin's panel shows, so staff never download it.
const SqlCode = dynamic(() => import("./SqlCode"), { ssr: false });

const COPY_LABELS = { idle: "Copy", copied: "Copied", failed: "Couldn't copy" };

/** The SQL behind an answer, for admins. Staff never get SQL from the API, so for them there is no panel. */
export function SqlPanel({ query, engine }: { query: QueryDetails | null; engine: string }) {
  const me = useMe();
  const [copy, setCopy] = useState<keyof typeof COPY_LABELS>("idle");
  const sql = query?.sql;
  if (me.data?.role !== "admin" || !sql) {
    return null;
  }

  function copySql(text: string) {
    navigator.clipboard.writeText(text).then(
      () => setCopy("copied"),
      () => setCopy("failed"),
    );
    setTimeout(() => setCopy("idle"), 2000);
  }

  return (
    <section aria-label="Generated SQL" className="overflow-hidden rounded-xl border">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b bg-muted/50 py-2 pr-2 pl-4">
        <p className="text-sm">
          <span className="font-semibold whitespace-nowrap">Generated SQL</span>{" "}
          <span className="whitespace-nowrap text-muted-foreground">· {[engine, "read-only"].filter(Boolean).join(" · ")}</span>
        </p>
        <Button variant="outline" onClick={() => copySql(sql)}>
          {copy === "copied" ? <Check aria-hidden data-icon="inline-start" /> : <Copy aria-hidden data-icon="inline-start" />}
          <span aria-live="polite">{COPY_LABELS[copy]}</span>
        </Button>
      </div>
      <div className="bg-slate-900 text-sm">
        <SqlCode value={sql} />
      </div>
    </section>
  );
}

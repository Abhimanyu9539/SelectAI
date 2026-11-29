"use client";

import { useQueryClient } from "@tanstack/react-query";
import { Bookmark } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { apiFetch } from "@/lib/api";
import { useSubmit } from "@/lib/useSubmit";

/** Keeps an answer's question, query and chart, as they are now, to run again from Saved queries. */
export function SaveQueryButton({ conversationId, turn }: { conversationId: string; turn: number }) {
  const queryClient = useQueryClient();
  const [saved, setSaved] = useState(false);
  const { pending, error, submit } = useSubmit();

  function save() {
    setSaved(false);
    submit(async () => {
      await apiFetch("/saved-queries", {
        method: "POST",
        body: JSON.stringify({ conversation_id: conversationId, turn }),
      });
      setSaved(true);
      await queryClient.invalidateQueries({ queryKey: ["saved-queries"] });
    });
  }

  return (
    <>
      <Button variant="ghost" disabled={pending} onClick={save}>
        <Bookmark aria-hidden data-icon="inline-start" />
        <span className="max-sm:sr-only">Save query</span>
      </Button>
      {saved && (
        <p role="status" className="order-last basis-full px-2 pb-1 text-sm text-emerald-700">
          Saved. Find it under{" "}
          <Link href="/saved" className="font-medium underline underline-offset-4">
            Saved queries
          </Link>
          .
        </p>
      )}
      {error && (
        <p role="alert" className="order-last basis-full px-2 pb-1 text-sm text-destructive">
          {error}
        </p>
      )}
    </>
  );
}

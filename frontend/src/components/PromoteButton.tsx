"use client";

import { useQueryClient } from "@tanstack/react-query";
import { BadgeCheck } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { ExampleDialog, type ExampleText } from "@/components/ExampleDialog";
import { Button } from "@/components/ui/button";
import { apiFetch } from "@/lib/api";

/** Adds a question and its SQL to the verified examples, after the admin has checked both. */
export function PromoteButton({
  url,
  connectionId,
  start,
}: {
  /** The API path that takes it: from an answer's feedback, or from a saved query. */
  url: string;
  connectionId: string;
  start: ExampleText;
}) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [added, setAdded] = useState(false);

  async function promote(example: ExampleText) {
    await apiFetch(url, { method: "POST", body: JSON.stringify(example) });
    await queryClient.invalidateQueries({ queryKey: ["examples", connectionId] });
    setAdded(true);
  }

  return (
    <>
      <Button
        variant="outline"
        className="bg-card"
        onClick={() => {
          setAdded(false);
          setOpen(true);
        }}
      >
        <BadgeCheck aria-hidden data-icon="inline-start" />
        Promote to verified example
      </Button>
      {added && (
        <p role="status" className="text-sm text-emerald-700">
          Added to{" "}
          <Link
            href={`/settings/examples?connection=${encodeURIComponent(connectionId)}`}
            className="font-medium underline underline-offset-4"
          >
            Verified examples
          </Link>
          .
        </p>
      )}
      <ExampleDialog
        start={open ? start : null}
        title="Promote to verified example"
        description="Select AI follows this SQL on similar questions, for everyone who can see its tables. Check it first."
        onSave={promote}
        onClose={() => setOpen(false)}
      />
    </>
  );
}

"use client";

import { useState } from "react";

import { SqlField } from "@/components/SqlField";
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
import { Textarea } from "@/components/ui/textarea";
import type { VerifiedExample } from "@/lib/types";
import { useSubmit } from "@/lib/useSubmit";

/** What an admin writes of an example. The API fills in the rest. */
export type ExampleText = Pick<VerifiedExample, "question" | "sql">;

/** The form for a verified example, open while there is a `start`. It stays open when the API refuses the SQL. */
export function ExampleDialog({
  start,
  title,
  description,
  onSave,
  onClose,
}: {
  start: ExampleText | null;
  title: string;
  description: string;
  onSave: (example: ExampleText) => Promise<void>;
  onClose: () => void;
}) {
  return (
    <Dialog open={start !== null} onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="max-h-[calc(100dvh-2rem)] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{description}</DialogDescription>
        </DialogHeader>
        {start && (
          <ExampleForm
            start={start}
            onSave={async (example) => {
              await onSave(example);
              onClose();
            }}
          />
        )}
      </DialogContent>
    </Dialog>
  );
}

function ExampleForm({ start, onSave }: { start: ExampleText; onSave: (example: ExampleText) => Promise<void> }) {
  const [question, setQuestion] = useState(start.question);
  const [sql, setSql] = useState(start.sql);
  const { pending, error, submit } = useSubmit();

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        submit(() => onSave({ question, sql }));
      }}
      className="grid min-w-0 gap-4"
    >
      <label className="flex flex-col gap-1.5 font-medium">
        Question
        <Textarea value={question} maxLength={2000} onChange={(event) => setQuestion(event.target.value)} />
      </label>
      <SqlField label="SQL" value={sql} onChange={setSql} />
      {error && (
        <p role="alert" className="break-words text-destructive">
          {error}
        </p>
      )}
      <DialogFooter>
        <DialogClose render={<Button variant="outline" />}>Cancel</DialogClose>
        <Button type="submit" disabled={pending || !question.trim() || !sql.trim()}>
          Save example
        </Button>
      </DialogFooter>
    </form>
  );
}

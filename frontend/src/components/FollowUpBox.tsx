"use client";

import { Database, SendHorizontal } from "lucide-react";
import { useState } from "react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";

type Props = {
  database: string;
  /** True unless the last turn is answered or failed. */
  disabled: boolean;
  pending: boolean;
  error: string | null;
  /** Posts the follow-up; calls onSent once the API has taken it. */
  onSend: (question: string, onSent: () => void) => void;
};

/** Asks a follow-up in the same conversation, on the same database. */
export function FollowUpBox({ database, disabled, pending, error, onSend }: Props) {
  const [question, setQuestion] = useState("");
  const blocked = disabled || pending || question.trim() === "";

  function submit() {
    if (!blocked) {
      onSend(question.trim(), () => setQuestion(""));
    }
  }

  return (
    <div>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          submit();
        }}
        className="rounded-2xl border bg-card p-4 shadow-sm transition-colors focus-within:border-ring focus-within:ring-3 focus-within:ring-ring/30"
      >
        <label htmlFor="follow-up" className="text-sm font-medium text-muted-foreground">
          Ask a follow-up
        </label>
        <textarea
          id="follow-up"
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          onKeyDown={(event) => {
            // Enter sends; Shift+Enter adds a line. Not while an IME is composing text.
            if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault();
              submit();
            }
          }}
          rows={2}
          maxLength={2000}
          placeholder={disabled ? "You can ask a follow-up when Select AI has answered." : "e.g. Break that down by shift"}
          className="mt-1 w-full resize-none bg-transparent outline-none placeholder:text-muted-foreground/70"
        />
        <div className="mt-2 flex flex-wrap items-center gap-3">
          <span className="flex items-center gap-1.5 rounded-lg border bg-background px-3 py-1.5 font-mono text-sm">
            <Database aria-hidden className="size-4 text-muted-foreground" />
            {database}
          </span>
          <span className="text-sm text-muted-foreground">Read-only, up to 1,000 rows</span>
          <Button type="submit" disabled={blocked} className="ml-auto h-9 px-4">
            {pending ? "Sending…" : "Send"}
            <SendHorizontal aria-hidden data-icon="inline-end" />
          </Button>
        </div>
      </form>
      {error && (
        <Alert variant="destructive" className="mt-3">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}
    </div>
  );
}

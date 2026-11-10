"use client";

import { ArrowUp, Database, LoaderCircle } from "lucide-react";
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
        className="rounded-2xl border bg-card px-4 pt-3 pb-2 shadow-sm transition-colors focus-within:border-ring focus-within:ring-3 focus-within:ring-ring/30"
      >
        <label htmlFor="follow-up" className="sr-only">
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
          // One line to start; grows with the text up to 12rem, then scrolls.
          rows={1}
          maxLength={2000}
          placeholder={disabled ? "You can ask a follow-up when Select AI has answered." : "Ask a follow-up…"}
          className="field-sizing-content max-h-48 w-full resize-none bg-transparent outline-none placeholder:text-muted-foreground/70"
        />
        <div className="mt-1 flex items-center gap-3">
          <span className="flex min-w-0 items-center gap-1.5 text-xs text-muted-foreground">
            <Database aria-hidden className="size-3.5 shrink-0" />
            <span className="truncate">
              <span className="font-mono">{database}</span> · Read-only, up to 1,000 rows
            </span>
          </span>
          <Button
            type="submit"
            size="icon"
            disabled={blocked}
            aria-label={pending ? "Sending" : "Send"}
            className="ml-auto shrink-0 rounded-full"
          >
            {pending ? <LoaderCircle aria-hidden className="animate-spin motion-reduce:animate-none" /> : <ArrowUp aria-hidden />}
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

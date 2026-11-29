"use client";

import { ArrowUp, LoaderCircle } from "lucide-react";
import { useState } from "react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";

type Props = {
  /** True unless the last turn is answered or failed. */
  disabled: boolean;
  pending: boolean;
  error: string | null;
  /** Posts the follow-up; calls onSent once the API has taken it. */
  onSend: (question: string, onSent: () => void) => void;
};

/** Asks a follow-up in the same conversation, on the same database. */
export function FollowUpBox({ disabled, pending, error, onSend }: Props) {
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
        className="flex items-end gap-3 rounded-2xl border bg-card py-2 pr-2 pl-4 shadow-sm transition-colors focus-within:border-ring focus-within:ring-3 focus-within:ring-ring/30"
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
          className="field-sizing-content max-h-48 min-w-0 flex-1 resize-none bg-transparent py-1 outline-none placeholder:text-muted-foreground/70"
        />
        <Button type="submit" size="icon" disabled={blocked} aria-label={pending ? "Sending" : "Send"} className="rounded-full">
          {pending ? <LoaderCircle aria-hidden className="animate-spin motion-reduce:animate-none" /> : <ArrowUp aria-hidden />}
        </Button>
      </form>
      {error && (
        <Alert variant="destructive" className="mt-3">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}
    </div>
  );
}

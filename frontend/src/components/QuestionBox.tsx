"use client";

import { Database, SendHorizontal } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { engineName } from "@/lib/format";
import type { Connection } from "@/lib/types";

type Props = {
  connections: Connection[];
  connectionId: string | null;
  onConnectionChange: (id: string) => void;
  onAsk: (question: string) => void;
  pending: boolean;
};

export function QuestionBox({ connections, connectionId, onConnectionChange, onAsk, pending }: Props) {
  const [question, setQuestion] = useState("");
  const disabled = pending || question.trim() === "" || connectionId === null;
  const items = connections.map((c) => ({ value: c.id, label: `${c.name} · ${engineName(c.engine)}` }));

  function submit() {
    if (!disabled) {
      onAsk(question.trim());
    }
  }

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        submit();
      }}
      className="overflow-hidden rounded-2xl border bg-card shadow-lg shadow-slate-900/10 transition-colors focus-within:border-ring focus-within:ring-3 focus-within:ring-ring/30"
    >
      <label htmlFor="question" className="block px-5 pt-5 text-sm font-medium text-muted-foreground">
        Your question
      </label>
      <textarea
        id="question"
        value={question}
        onChange={(event) => setQuestion(event.target.value)}
        onKeyDown={(event) => {
          // Enter asks; Shift+Enter adds a line. Not while an IME is composing text.
          if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
            event.preventDefault();
            submit();
          }
        }}
        rows={3}
        maxLength={2000}
        autoFocus
        placeholder="e.g. Which mill had the most downtime in the last 7 days?"
        className="block w-full resize-none bg-transparent px-5 pt-2 pb-4 text-lg outline-none placeholder:text-muted-foreground/70"
      />
      <div className="flex flex-wrap items-center gap-3 border-t bg-muted/60 px-5 py-3">
        <Select
          items={items}
          value={connectionId}
          onValueChange={(id) => id && onConnectionChange(id)}
          disabled={connections.length === 0}
        >
          <SelectTrigger aria-label="Database" className="min-w-52 bg-card px-3 data-[size=default]:h-10">
            <Database aria-hidden className="text-muted-foreground" />
            <SelectValue placeholder="No database" />
          </SelectTrigger>
          <SelectContent>
            {items.map((item) => (
              <SelectItem key={item.value} value={item.value}>
                {item.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <span className="text-sm text-muted-foreground">Read-only, up to 1,000 rows</span>
        <Button type="submit" disabled={disabled} className="ml-auto h-10 px-5 text-base">
          {pending ? "Asking…" : "Ask"}
          <SendHorizontal aria-hidden data-icon="inline-end" />
        </Button>
      </div>
    </form>
  );
}

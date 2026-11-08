"use client";

import { Send } from "lucide-react";
import { useId, useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import type { ClarifyRequest } from "@/lib/events";
import { useReply } from "@/lib/useReply";
import { cn } from "@/lib/utils";

/** Select AI's question when a question could mean more than one thing: pick an option or type an answer. */
export function ClarifyCard({
  conversationId,
  request,
  reconnect,
}: {
  conversationId: string;
  request: ClarifyRequest;
  reconnect: () => void;
}) {
  const { sent, error, send } = useReply(conversationId, reconnect);
  const [picked, setPicked] = useState<string | null>(null);
  const [typed, setTyped] = useState("");
  const inputId = useId();

  function choose(label: string) {
    setPicked(label);
    send({ choice: label });
  }

  return (
    <div className="space-y-4">
      <p className="text-[17px] leading-relaxed">{request.question}</p>
      <ul className="space-y-2">
        {request.options.map((option) => (
          <li key={option.label}>
            <button
              type="button"
              onClick={() => choose(option.label)}
              disabled={sent}
              aria-pressed={sent && picked === option.label}
              className={cn(
                "w-full rounded-xl border px-4 py-3 text-left transition-colors outline-none hover:border-primary/40 hover:bg-primary/5 focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/30 disabled:pointer-events-none",
                sent && (picked === option.label ? "border-primary bg-primary/5" : "opacity-60"),
              )}
            >
              <span className="block font-medium">{option.label}</span>
              <span className="block text-sm text-muted-foreground">{option.detail}</span>
              {option.tables.length > 0 && (
                <span className="mt-2 flex flex-wrap gap-1.5">
                  {option.tables.map((table) => (
                    <span key={table} className="rounded-md bg-muted px-1.5 py-0.5 font-mono text-xs">
                      {table}
                    </span>
                  ))}
                </span>
              )}
            </button>
          </li>
        ))}
      </ul>

      <form
        className="space-y-1.5"
        onSubmit={(e) => {
          e.preventDefault();
          if (typed.trim()) {
            send({ typed_reply: typed.trim() });
          }
        }}
      >
        <label htmlFor={inputId} className="text-sm font-medium">
          Or type your answer
        </label>
        <div className="flex gap-2">
          <Input id={inputId} value={typed} onChange={(e) => setTyped(e.target.value)} disabled={sent} className="h-9" />
          <Button type="submit" size="lg" disabled={sent || !typed.trim()}>
            Send
            <Send aria-hidden data-icon="inline-end" />
          </Button>
        </div>
      </form>

      {error && (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      )}
      <p className="text-sm text-muted-foreground">
        Select AI asks when a question could mean more than one thing, instead of guessing.
      </p>
    </div>
  );
}

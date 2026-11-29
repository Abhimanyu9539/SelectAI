"use client";

import { useQueryClient } from "@tanstack/react-query";
import { ThumbsDown, ThumbsUp } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { apiFetch } from "@/lib/api";
import type { Rating } from "@/lib/types";
import { useSubmit } from "@/lib/useSubmit";

const CHOSEN = "fill-primary/20 text-primary";

/** Rates an answer for the admins' review queue. A thumbs down first asks what was wrong, on a line of its own under
 *  the row the buttons are in. */
export function FeedbackButtons({
  conversationId,
  turn,
  rating,
}: {
  conversationId: string;
  turn: number;
  /** The user's current choice. */
  rating: Rating | undefined;
}) {
  const queryClient = useQueryClient();
  const [asking, setAsking] = useState(false);
  const [sent, setSent] = useState(false);
  const { pending, error, submit } = useSubmit();

  function send(choice: Rating, comment?: string) {
    setSent(false);
    submit(async () => {
      await apiFetch("/feedback", {
        method: "POST",
        body: JSON.stringify({ conversation_id: conversationId, turn, rating: choice, comment }),
      });
      await queryClient.invalidateQueries({ queryKey: ["conversation", conversationId] });
      setAsking(false);
      setSent(true);
    });
  }

  return (
    <>
      <div role="group" aria-label="Rate this answer" className="ml-auto flex items-center text-sm text-muted-foreground">
        <Button
          variant="ghost"
          size="icon"
          aria-label="Thumbs up"
          aria-pressed={rating === "up"}
          disabled={pending}
          onClick={() => send("up")}
        >
          <ThumbsUp aria-hidden className={rating === "up" ? CHOSEN : undefined} />
        </Button>
        <Button
          variant="ghost"
          size="icon"
          aria-label="Thumbs down"
          aria-pressed={rating === "down"}
          aria-expanded={asking}
          disabled={pending}
          onClick={() => setAsking(!asking)}
        >
          <ThumbsDown aria-hidden className={rating === "down" ? CHOSEN : undefined} />
        </Button>
        {sent && !asking && (
          <p role="status" className="order-first mx-2 text-emerald-700">
            Thanks for the feedback.
          </p>
        )}
      </div>
      {asking && (
        <form
          onSubmit={(event) => {
            event.preventDefault();
            send("down", String(new FormData(event.currentTarget).get("comment")));
          }}
          className="basis-full space-y-2 p-2 text-sm"
        >
          <label className="flex flex-col gap-1.5 font-medium">
            What was wrong? (optional)
            <Textarea name="comment" maxLength={1000} autoFocus />
          </label>
          {rating === "down" && (
            <p className="text-muted-foreground">You have rated this answer before. Sending replaces that comment.</p>
          )}
          <div className="flex gap-2">
            <Button type="submit" disabled={pending}>
              Send
            </Button>
            <Button variant="outline" disabled={pending} onClick={() => setAsking(false)}>
              Cancel
            </Button>
          </div>
        </form>
      )}
      {error && (
        <p role="alert" className="basis-full px-2 pb-1 text-sm text-destructive">
          {error}
        </p>
      )}
    </>
  );
}

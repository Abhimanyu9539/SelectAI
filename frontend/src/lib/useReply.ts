import { useState } from "react";

import { ApiError, apiFetch } from "./api";
import type { ResumeReply } from "./types";

/**
 * Answers a paused turn (a clarify or a go-ahead) once, then follows the stream again.
 * After the first send the card stays sent, so a double click can't send twice.
 */
export function useReply(conversationId: string, reconnect: () => void) {
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function send(reply: ResumeReply) {
    if (sent) {
      return;
    }
    setSent(true);
    setError(null);
    apiFetch(`/conversations/${conversationId}/resume`, { method: "POST", body: JSON.stringify(reply) }).then(
      reconnect,
      (e: unknown) => {
        if (e instanceof ApiError && e.status === 409) {
          // Answered already, in another tab or by a reply that got there first: catch up with the stream.
          setError("Already answered.");
          reconnect();
        } else {
          setError(e instanceof Error ? e.message : "Something went wrong.");
          setSent(false);
        }
      },
    );
  }

  return { sent, error, send };
}

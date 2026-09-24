"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { apiFetch } from "./api";
import { applyEvent, emptyView, type ConversationView } from "./events";
import type { ConversationDetail, StreamEvent } from "./types";

/**
 * The live view of one conversation: replays its events, then follows the running turn.
 * Call reconnect() after posting a follow-up or a resume, to follow the new turn.
 */
export function useConversationStream(id: string): { view: ConversationView; reconnect: () => void } {
  // The latest view, readable inside the event handler without waiting for a render.
  const latest = useRef(emptyView);
  const [view, setView] = useState(emptyView);
  const [connection, setConnection] = useState(0);

  useEffect(() => {
    let closed = false;
    const apply = (event: StreamEvent) => {
      latest.current = applyEvent(latest.current, event);
      setView(latest.current);
    };

    // If the connection drops, the browser reconnects by itself and the API resumes after Last-Event-ID.
    const es = new EventSource(`/api/conversations/${id}/events?after=${latest.current.lastSeq}`);
    es.onmessage = (message) => {
      const event: StreamEvent = JSON.parse(message.data);
      apply(event);
      if (event.type !== "stream.end") {
        return;
      }
      es.close();
      if (latest.current.status === "running") {
        // The stream ended mid-turn: the API restarted and failed the turn without an error event.
        // The conversation itself says why.
        apiFetch<ConversationDetail>(`/conversations/${id}`)
          .then((detail) => {
            if (!closed && detail.status === "failed") {
              apply({ seq: 0, type: "error", payload: { message: detail.error } });
            }
          })
          .catch(() => {});
      }
    };
    return () => {
      closed = true;
      es.close();
    };
  }, [id, connection]);

  const reconnect = useCallback(() => setConnection((n) => n + 1), []);
  return { view, reconnect };
}

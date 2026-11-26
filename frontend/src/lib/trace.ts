// The names a stored conversation's parts get in the review trace.

import type { TraceMessage } from "./types";

/** "2 · assistant · thinking, run_sql": where a message is, who wrote it, and the tools or types of its parts. */
export function messageLabel({ position, role, content }: TraceMessage): string {
  return `${position} · ${role} · ${content.map((part) => part.name ?? part.type).join(", ")}`;
}

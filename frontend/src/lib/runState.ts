// A query run without the agent: which phase it is in, and polling one that runs in the background.

import type { RunView } from "./types";

export type RunPhase = "idle" | "running" | "approval" | "done" | "failed";

export const POLL_MS = 2_000;
/** A little over the 5 minutes an approved query may run. */
export const MAX_POLL_MS = 360_000;

const PHASES: Record<RunView["status"], RunPhase> = {
  ok: "done",
  needs_approval: "approval",
  running: "running",
  rejected: "failed",
  timeout: "failed",
  error: "failed",
};

export function phaseOf(view: RunView): RunPhase {
  return PHASES[view.status];
}

/** A run that has been sent and has no reply yet. */
export const RUNNING: RunView = {
  status: "running",
  reason: null,
  result_id: null,
  rows_returned: null,
  truncated: false,
  duration_s: null,
  approval: null,
};

/** For a run that failed before the API could say how, such as a refused request. */
export function failedRun(reason: string): RunView {
  return { ...RUNNING, status: "error", reason };
}

/** Calls `get` every POLL_MS until the run has ended. Stops early once `wanted` says no. */
export async function pollRun(get: () => Promise<RunView>, wanted: () => boolean): Promise<RunView> {
  const deadline = Date.now() + MAX_POLL_MS;
  while (Date.now() < deadline) {
    await new Promise((resolve) => setTimeout(resolve, POLL_MS));
    if (!wanted()) {
      break;
    }
    const view = await get();
    if (view.status !== "running") {
      return view;
    }
  }
  return failedRun("This query is taking longer than expected.");
}

import { useRef, useState } from "react";

import { apiFetch } from "./api";
import { failedRun, phaseOf, pollRun, RUNNING, type RunPhase } from "./runState";
import type { RunView } from "./types";

/**
 * Runs a query without the agent. `view` is the latest run's; a failed one has its reason.
 * After needs_approval, `approve` runs it in the background and polls until it ends. `body` goes with both requests.
 * `onDone` is for a run that gave a result: it still counts as running until that is through.
 */
export function useDirectRun({
  runUrl,
  approveUrl,
  body,
  onDone,
}: {
  runUrl: string;
  approveUrl: string;
  body?: object;
  onDone?: () => Promise<void>;
}) {
  const [view, setView] = useState<RunView | null>(null);
  // The number of the latest run. An older one, or one still going after a reset, is dropped. Leaving the page doesn't
  // drop it: Next.js keeps the page, so the result is there when the user comes back.
  const latest = useRef(0);

  const post = <T>(url: string) => apiFetch<T>(url, { method: "POST", body: body && JSON.stringify(body) });

  async function start(work: (wanted: () => boolean) => Promise<RunView>) {
    latest.current += 1;
    const mine = latest.current;
    const wanted = () => latest.current === mine;
    setView(RUNNING);
    let ended: RunView;
    try {
      ended = await work(wanted);
      if (wanted() && ended.status === "ok") {
        await onDone?.();
      }
    } catch (e) {
      ended = failedRun(e instanceof Error ? e.message : "Something went wrong.");
    }
    if (wanted()) {
      setView(ended);
    }
  }

  const phase: RunPhase = view ? phaseOf(view) : "idle";
  return {
    phase,
    view,
    run: () => start(() => post<RunView>(runUrl)),
    approve: () =>
      start(async (wanted) => {
        const { run_id } = await post<{ run_id: string }>(approveUrl);
        return pollRun(() => apiFetch<RunView>(`/query-runs/${run_id}`), wanted);
      }),
    reset: () => {
      latest.current += 1;
      setView(null);
    },
  };
}

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { failedRun, MAX_POLL_MS, phaseOf, POLL_MS, pollRun, RUNNING, type RunPhase } from "./runState";
import type { RunView } from "./types";

const done: RunView = { ...RUNNING, status: "ok", result_id: "r1", rows_returned: 4, duration_s: 0.4 };

describe("phaseOf", () => {
  const phases: [RunView["status"], RunPhase][] = [
    ["ok", "done"],
    ["needs_approval", "approval"],
    ["running", "running"],
    ["rejected", "failed"],
    ["timeout", "failed"],
    ["error", "failed"],
  ];
  it.each(phases)("%s is %s", (status, phase) => {
    expect(phaseOf({ ...RUNNING, status })).toBe(phase);
  });
});

describe("pollRun", () => {
  beforeEach(() => void vi.useFakeTimers());
  afterEach(() => void vi.useRealTimers());

  it("asks every 2 s until the run has ended", async () => {
    const get = vi.fn().mockResolvedValueOnce(RUNNING).mockResolvedValueOnce(RUNNING).mockResolvedValueOnce(done);
    const run = pollRun(get, () => true);

    await vi.advanceTimersByTimeAsync(POLL_MS - 1);
    expect(get).toHaveBeenCalledTimes(0);
    await vi.advanceTimersByTimeAsync(2 * POLL_MS + 1);

    expect(await run).toEqual(done);
    expect(get).toHaveBeenCalledTimes(3);
  });

  it("gives up after 6 minutes", async () => {
    const get = vi.fn().mockResolvedValue(RUNNING);
    const run = pollRun(get, () => true);

    await vi.advanceTimersByTimeAsync(MAX_POLL_MS);

    expect(await run).toEqual(failedRun("This query is taking longer than expected."));
    expect(get).toHaveBeenCalledTimes(MAX_POLL_MS / POLL_MS);
  });

  it("stops asking once nobody wants the run any more", async () => {
    let wanted = true;
    const get = vi.fn().mockResolvedValue(RUNNING);
    void pollRun(get, () => wanted);

    await vi.advanceTimersByTimeAsync(POLL_MS);
    wanted = false;
    await vi.advanceTimersByTimeAsync(10 * POLL_MS);

    expect(get).toHaveBeenCalledTimes(1);
  });
});

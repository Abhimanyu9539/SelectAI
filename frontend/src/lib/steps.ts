// Select AI often writes, checks and runs more than one version of a query. The list of steps shows each kind once.

import type { Step } from "./events";

export type ShownStep = { id: string; label: string; state: "running" | "done" | "problem" };

// In the order they are listed. `worked` tells a try that went well from one that was rejected, failed or timed out:
// only the label says so. The user's own replies have none: each one is a different choice, so all of them show.
const KINDS: { kind: string; worked?: RegExp }[] = [
  { kind: "read_schema", worked: /^Read schema/ },
  { kind: "clarify" },
  { kind: "write_sql", worked: /^Wrote SQL/ },
  { kind: "check", worked: /^Checked it$/ },
  { kind: "approval" },
  { kind: "run", worked: /^Ran it · \d/ },
];

/** The steps to list. Of a repeated one: the try that is running, or else the last that worked, or else the last. */
export function shownSteps(steps: Step[]): ShownStep[] {
  return KINDS.flatMap(({ kind, worked }): ShownStep[] => {
    const tries = steps.filter((step) => step.kind === kind);
    if (!worked) {
      return tries.map((step) => ({ id: step.stepId, label: step.label, state: "done" }));
    }
    const one = tries.find((step) => !step.done) ?? tries.findLast((step) => worked.test(step.label)) ?? tries.at(-1);
    if (!one) {
      return [];
    }
    return [{ id: kind, label: one.label, state: !one.done ? "running" : worked.test(one.label) ? "done" : "problem" }];
  });
}

import { Check, LoaderCircle } from "lucide-react";

import type { Step } from "@/lib/events";

/** One chip per agent step: a spinner while it runs, a tick when it's done. `working` adds a spinner chip
 *  for the gaps between steps, while Select AI is thinking. */
export function StepChips({ steps, working }: { steps: Step[]; working: boolean }) {
  const busy = steps.some((s) => !s.done);
  if (steps.length === 0 && !working) {
    return null;
  }
  return (
    <ul aria-label="Steps" className="flex flex-wrap gap-2">
      {steps.map((step) => (
        <Chip key={step.stepId} label={step.label} done={step.done} />
      ))}
      {working && !busy && <Chip label="Thinking" done={false} />}
    </ul>
  );
}

function Chip({ label, done }: { label: string; done: boolean }) {
  // "Ran it · 0.42 s, 4 rows": the name in bold, the detail after it.
  const [name, ...rest] = label.split(" · ");
  return (
    <li className="flex items-center gap-1.5 rounded-full bg-muted px-3 py-1.5 text-sm">
      {done ? (
        <Check aria-hidden className="size-4 text-emerald-600" />
      ) : (
        <LoaderCircle aria-hidden className="size-4 animate-spin text-primary motion-reduce:animate-none" />
      )}
      <span className="font-medium">{name}</span>
      {rest.length > 0 && <span className="text-muted-foreground">· {rest.join(" · ")}</span>}
      {!done && <span className="sr-only">(running)</span>}
    </li>
  );
}

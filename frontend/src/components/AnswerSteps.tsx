"use client";

import { Check, ChevronDown, LoaderCircle, TriangleAlert } from "lucide-react";
import { useId, useState } from "react";

import { Button } from "@/components/ui/button";
import type { Step } from "@/lib/events";
import { shownSteps, type ShownStep } from "@/lib/steps";
import { cn } from "@/lib/utils";

/** The steps behind an answer: in sight until the answer shows, then folded away under a button.
 *  `working` adds a line for the gaps between steps, while Select AI is thinking. */
export function AnswerSteps({ steps, working, answered }: { steps: Step[]; working: boolean; answered: boolean }) {
  const [open, setOpen] = useState(false);
  const listId = useId();
  const shown = shownSteps(steps);
  const running = shown.some((step) => step.state === "running");

  if (!answered) {
    const thinking: ShownStep[] = working && !running ? [{ id: "thinking", label: "Thinking…", state: "running" }] : [];
    return <StepList steps={[...shown, ...thinking]} />;
  }
  if (shown.length === 0) {
    return null;
  }
  return (
    <div>
      <Button
        variant="ghost"
        size="sm"
        aria-expanded={open}
        aria-controls={listId}
        onClick={() => setOpen(!open)}
        className="-my-1 -ml-2 px-2 text-muted-foreground"
      >
        {/* A last step that went wrong shows without opening the list. */}
        <Marker state={running ? "running" : shown[shown.length - 1].state} />
        Steps
        <ChevronDown aria-hidden className={cn("transition-transform motion-reduce:transition-none", open && "rotate-180")} />
      </Button>
      {open && (
        <div id={listId} className="mt-2">
          <StepList steps={shown} />
        </div>
      )}
    </div>
  );
}

function StepList({ steps }: { steps: ShownStep[] }) {
  if (steps.length === 0) {
    return null;
  }
  return (
    <ol aria-label="Steps" className="space-y-1 rounded-lg bg-muted px-3 py-2 text-sm">
      {steps.map((step) => {
        // "Ran it · 0.42 s, 4 rows": the name, and the detail after it.
        const [name, ...detail] = step.label.split(" · ");
        return (
          <li key={step.id} className="flex items-center gap-2">
            <Marker state={step.state} />
            <span className="font-medium">{name}</span>
            <span className="text-muted-foreground">{detail.join(" · ")}</span>
          </li>
        );
      })}
    </ol>
  );
}

function Marker({ state }: { state: ShownStep["state"] }) {
  switch (state) {
    case "running":
      return <LoaderCircle aria-hidden className="size-3.5 shrink-0 animate-spin text-primary motion-reduce:animate-none" />;
    case "done":
      return <Check aria-hidden className="size-3.5 shrink-0 text-emerald-600" />;
    case "problem":
      return <TriangleAlert aria-hidden className="size-3.5 shrink-0 text-amber-600" />;
  }
}

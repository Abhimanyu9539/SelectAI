// The conversation page as pure logic: fold the stream's events into a view.
// Replaying events the view already has changes nothing, so a page can reconnect and replay freely.

import type { AnswerSpec, ConversationStatus, QueryDetails, StreamEvent } from "./types";

export type Step = { stepId: string; kind: string; label: string; done: boolean };

export type ClarifyRequest = {
  question: string;
  options: { label: string; detail: string; tables: string[] }[];
};

/** Staff get it without sql and narrower.sql. */
export type ApprovalRequest = {
  sql?: string;
  reason: string;
  rows_scanned_estimate: number;
  scan_limit: number;
  estimated_time: string | null;
  tables: string[];
  narrower: { label: string; sql?: string; rows_scanned_estimate: number | null };
};

export type CompletedAnswer = {
  answer: AnswerSpec;
  result_id: string | null;
  query: QueryDetails | null;
};

export type TurnView = {
  turn: number;
  question: string;
  steps: Step[];
  clarify?: ClarifyRequest;
  approval?: ApprovalRequest;
  answerText: string;
  answer?: CompletedAnswer;
  error?: string;
};

export type ConversationView = { lastSeq: number; status: ConversationStatus; turns: TurnView[] };

// A new conversation is running its first turn.
export const emptyView: ConversationView = { lastSeq: 0, status: "running", turns: [] };

type StepPayload = { step_id: string; kind: string; label: string };

/** Returns a new view; never changes the one it is given. */
export function applyEvent(view: ConversationView, ev: StreamEvent): ConversationView {
  // seq 0 marks a transient event (answer.delta, stream.end): never stored, so never a duplicate.
  if (ev.seq > 0 && ev.seq <= view.lastSeq) {
    return view;
  }
  const next = { ...view, lastSeq: Math.max(view.lastSeq, ev.seq) };
  const p = ev.payload;

  switch (ev.type) {
    case "turn.started": {
      const turn: TurnView = {
        turn: p.turn as number,
        question: p.question as string,
        steps: [],
        answerText: "",
      };
      return { ...next, status: "running", turns: [...view.turns, turn] };
    }
    case "step.started": {
      const step = p as StepPayload;
      return updateTurn(next, (t) =>
        t.steps.some((s) => s.stepId === step.step_id)
          ? t
          : { ...t, steps: [...t.steps, { stepId: step.step_id, kind: step.kind, label: step.label, done: false }] },
      );
    }
    case "step.finished": {
      const step = p as StepPayload;
      const done: Step = { stepId: step.step_id, kind: step.kind, label: step.label, done: true };
      return {
        ...updateTurn(next, (t) => {
          const steps = t.steps.some((s) => s.stepId === step.step_id)
            ? t.steps.map((s) => (s.stepId === step.step_id ? done : s))
            : [...t.steps, done];
          return {
            ...t,
            steps,
            clarify: step.kind === "clarify" ? undefined : t.clarify,
            approval: step.kind === "approval" ? undefined : t.approval,
          };
        }),
        status: "running",
      };
    }
    case "clarify.requested":
      return {
        ...updateTurn(next, (t) => ({ ...t, clarify: p as ClarifyRequest })),
        status: "awaiting_clarification",
      };
    case "approval.requested":
      return {
        ...updateTurn(next, (t) => ({ ...t, approval: p as ApprovalRequest })),
        status: "awaiting_approval",
      };
    case "answer.delta":
      // A live delta can arrive after a replay already brought the finished answer; it is stale then.
      return updateTurn(next, (t) => (t.answer ? t : { ...t, answerText: t.answerText + (p.text as string) }));
    case "answer.completed": {
      const completed = p as CompletedAnswer;
      return {
        ...updateTurn(next, (t) => ({ ...t, answer: completed, answerText: completed.answer.answer })),
        status: "answered",
      };
    }
    case "error":
      return {
        ...updateTurn(next, (t) => ({ ...t, error: p.message as string })),
        status: "failed",
      };
    default:
      // stream.end, and any type this page doesn't know.
      return next;
  }
}

/** Every event after turn.started belongs to the latest turn. */
function updateTurn(view: ConversationView, change: (turn: TurnView) => TurnView): ConversationView {
  if (view.turns.length === 0) {
    return view;
  }
  const last = view.turns.length - 1;
  return { ...view, turns: view.turns.map((t, i) => (i === last ? change(t) : t)) };
}

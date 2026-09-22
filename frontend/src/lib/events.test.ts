import { describe, expect, it } from "vitest";

import { applyEvent, emptyView, type ConversationView } from "./events";
import type { StreamEvent } from "./types";

function ev(seq: number, type: string, payload: Record<string, unknown> = {}): StreamEvent {
  return { seq, type, payload };
}

function apply(events: StreamEvent[], view: ConversationView = emptyView): ConversationView {
  return events.reduce(applyEvent, view);
}

// Payloads shaped like the backend's (agent/loop.py).
const START = ev(1, "turn.started", { turn: 1, question: "Which mill had the most downtime?" });
const READ_STARTED = ev(2, "step.started", { step_id: "toolu_1", kind: "read_schema", label: "Reading schema" });
const READ_FINISHED = ev(3, "step.finished", { step_id: "toolu_1", kind: "read_schema", label: "Read 3 tables" });

const CLARIFY = {
  question: "Which scrap do you mean?",
  options: [
    { label: "Coil scrap", detail: "Tonnes cut from finished coils", tables: ["coil_scrap"] },
    { label: "Slab rejections", detail: "Slabs rejected before rolling", tables: ["slab_rejections"] },
  ],
};

const APPROVAL = {
  sql: "SELECT * FROM coil_events",
  reason: "Counting every coil event needs a full scan.",
  rows_scanned_estimate: 8_200_000,
  scan_limit: 5_000_000,
  estimated_time: "about 40 seconds",
  tables: ["coil_events"],
  narrower: {
    label: "Last 7 days only",
    sql: "SELECT * FROM coil_events WHERE event_time >= CURRENT_DATE - 7",
    rows_scanned_estimate: 190_000,
  },
};

const ANSWER = {
  answer: {
    title: "Downtime by mill",
    answer: "Mill 3 had the most downtime: 14.2 hours.",
    result_id: "r-1",
    chart: null,
    follow_ups: ["By shift?", "Planned only?", "Last 30 days?"],
    tables_used: ["downtime_events", "mills"],
  },
  result_id: "r-1",
  query: { sql: "SELECT 1", rows_scanned_estimate: 1200, rows_returned: 4, truncated: false, duration_s: 0.12 },
};

describe("applyEvent", () => {
  it("ignores a stored event it has already applied", () => {
    const view = apply([START, READ_STARTED, START]);

    expect(view.turns).toHaveLength(1);
    expect(view.lastSeq).toBe(2);
  });

  it("raises lastSeq to a newer event's seq, and a seq-0 event leaves it", () => {
    const view = apply([START, READ_STARTED, ev(0, "answer.delta", { text: "Mill" })]);

    expect(view.lastSeq).toBe(2);
  });

  it("turn.started pushes a new turn and sets the status to running", () => {
    const answered = apply([START, ev(2, "answer.completed", ANSWER)]);

    const view = applyEvent(answered, ev(3, "turn.started", { turn: 2, question: "And by shift?" }));

    expect(view.status).toBe("running");
    expect(view.turns).toHaveLength(2);
    expect(view.turns[1]).toEqual({ turn: 2, question: "And by shift?", steps: [], answerText: "" });
  });

  it("applies the events after a turn.started to that newest turn", () => {
    const view = apply([
      START,
      ev(2, "answer.completed", ANSWER),
      ev(3, "turn.started", { turn: 2, question: "And by shift?" }),
      ev(4, "step.started", { step_id: "toolu_5", kind: "read_schema", label: "Reading schema" }),
    ]);

    expect(view.turns[0].steps).toEqual([]);
    expect(view.turns[1].steps).toHaveLength(1);
  });

  it("step.started adds a step that isn't done, once per step id", () => {
    const again = ev(3, "step.started", { step_id: "toolu_1", kind: "read_schema", label: "Reading again" });

    const view = apply([START, READ_STARTED, again]);

    expect(view.turns[0].steps).toEqual([
      { stepId: "toolu_1", kind: "read_schema", label: "Reading schema", done: false },
    ]);
  });

  describe("step.finished", () => {
    it("sets the label and marks the step done", () => {
      const view = apply([START, READ_STARTED, READ_FINISHED]);

      expect(view.turns[0].steps).toEqual([
        { stepId: "toolu_1", kind: "read_schema", label: "Read 3 tables", done: true },
      ]);
    });

    it("adds a step it hasn't seen, clears clarify for kind clarify and sets the status to running", () => {
      const answered = ev(3, "step.finished", { step_id: "toolu_9", kind: "clarify", label: "You picked · Coil scrap" });

      const view = apply([START, ev(2, "clarify.requested", CLARIFY), answered]);

      expect(view.status).toBe("running");
      expect(view.turns[0].clarify).toBeUndefined();
      expect(view.turns[0].steps).toEqual([
        { stepId: "toolu_9", kind: "clarify", label: "You picked · Coil scrap", done: true },
      ]);
    });

    it("clears approval for kind approval", () => {
      const decided = ev(3, "step.finished", { step_id: "toolu_8", kind: "approval", label: "Go-ahead · run" });

      const view = apply([START, ev(2, "approval.requested", APPROVAL), decided]);

      expect(view.status).toBe("running");
      expect(view.turns[0].approval).toBeUndefined();
    });
  });

  it("clarify.requested sets clarify and the status awaiting_clarification", () => {
    const view = apply([START, ev(2, "clarify.requested", CLARIFY)]);

    expect(view.status).toBe("awaiting_clarification");
    expect(view.turns[0].clarify).toEqual(CLARIFY);
  });

  it("approval.requested sets approval and the status awaiting_approval", () => {
    const view = apply([START, ev(2, "approval.requested", APPROVAL)]);

    expect(view.status).toBe("awaiting_approval");
    expect(view.turns[0].approval).toEqual(APPROVAL);
  });

  describe("answer.delta", () => {
    it("appends its text to answerText", () => {
      const view = apply([START, ev(0, "answer.delta", { text: "Mill 3 " }), ev(0, "answer.delta", { text: "had" })]);

      expect(view.turns[0].answerText).toBe("Mill 3 had");
    });

    it("is ignored once the turn has its answer, as a late live delta after a replay", () => {
      const view = apply([START, ev(2, "answer.completed", ANSWER), ev(0, "answer.delta", { text: " late" })]);

      expect(view.turns[0].answerText).toBe("Mill 3 had the most downtime: 14.2 hours.");
    });
  });

  it("answer.completed sets the answer, replaces answerText and sets the status answered", () => {
    const view = apply([START, ev(0, "answer.delta", { text: "Mill 3 h" }), ev(2, "answer.completed", ANSWER)]);

    expect(view.status).toBe("answered");
    expect(view.turns[0].answer).toEqual(ANSWER);
    expect(view.turns[0].answerText).toBe("Mill 3 had the most downtime: 14.2 hours.");
  });

  it("error sets the error and the status failed", () => {
    const view = apply([START, ev(2, "error", { message: "Select AI couldn't put its answer together." })]);

    expect(view.status).toBe("failed");
    expect(view.turns[0].error).toBe("Select AI couldn't put its answer together.");
  });

  it("stream.end changes nothing", () => {
    const before = apply([START, READ_STARTED]);

    expect(applyEvent(before, ev(0, "stream.end"))).toEqual(before);
  });

  it("gives the same view when a recorded turn is applied twice, as after a replay", () => {
    const recorded = [
      START,
      READ_STARTED,
      READ_FINISHED,
      ev(4, "step.started", { step_id: "write-toolu_2", kind: "write_sql", label: "Writing SQL" }),
      ev(5, "step.finished", { step_id: "write-toolu_2", kind: "write_sql", label: "Wrote SQL" }),
      ev(6, "step.started", { step_id: "toolu_2", kind: "check", label: "Checking it" }),
      ev(7, "step.finished", { step_id: "toolu_2", kind: "check", label: "Checked · 1,200 rows" }),
      ev(8, "step.started", { step_id: "toolu_3", kind: "run", label: "Running it" }),
      ev(9, "step.finished", { step_id: "toolu_3", kind: "run", label: "Ran · 4 rows" }),
      ev(10, "answer.completed", ANSWER),
    ];
    const once = apply(recorded);

    expect(apply(recorded, once)).toEqual(once);
    expect(once.turns[0].steps).toHaveLength(4);
  });

  it("doesn't change the view it is given", () => {
    const before = apply([START, READ_STARTED]);
    const snapshot = structuredClone(before);

    applyEvent(before, READ_FINISHED);
    applyEvent(before, ev(3, "clarify.requested", CLARIFY));

    expect(before).toEqual(snapshot);
  });
});

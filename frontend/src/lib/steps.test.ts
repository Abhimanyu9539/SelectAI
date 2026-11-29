import { describe, expect, it } from "vitest";

import type { Step } from "./events";
import { shownSteps } from "./steps";

let id = 0;
const step = (kind: string, label: string, done = true): Step => ({ stepId: `s${++id}`, kind, label, done });
const shown = (steps: Step[]) => shownSteps(steps).map((s) => [s.label, s.state]);

const schema = step("read_schema", "Read schema · 2 tables matched");
const wrote = step("write_sql", "Wrote SQL");
const checked = step("check", "Checked it");
const ran = step("run", "Ran it · 0.01 s, 4 rows");

describe("shownSteps", () => {
  it("shows a repeated step once, always in the same order", () => {
    expect(shown([schema, wrote, ran, wrote, checked, wrote, ran, wrote, checked])).toEqual([
      ["Read schema · 2 tables matched", "done"],
      ["Wrote SQL", "done"],
      ["Checked it", "done"],
      ["Ran it · 0.01 s, 4 rows", "done"],
    ]);
  });

  it("shows only the steps that happened", () => {
    expect(shown([])).toEqual([]);
    expect(shown([wrote, ran]).map(([label]) => label)).toEqual([wrote.label, ran.label]);
  });

  it("shows a step as running while any try is", () => {
    expect(shown([ran, step("run", "Running it", false)])).toEqual([["Running it", "running"]]);
  });

  it("ticks a step only when a try worked, and says what went wrong otherwise", () => {
    const problems = ["Ran it · timed out", "Ran it · failed", "Checked it · rejected", "Needs your go-ahead", "Couldn't run this step"];
    for (const label of problems) {
      expect(shown([step("run", label)])).toEqual([[label, "problem"]]);
    }
    expect(shown([step("check", "Checked it · rejected")])).toEqual([["Checked it · rejected", "problem"]]);
    expect(shown([ran, step("run", "Ran it · failed")])).toEqual([[ran.label, "done"]]);
  });

  it("shows each of the user's own replies", () => {
    const steps = [step("clarify", "You picked · Cast output"), step("clarify", "You picked · Mill 3"), step("approval", "Go-ahead · run")];
    expect(shown(steps)).toEqual(steps.map((s) => [s.label, "done"]));
  });
});

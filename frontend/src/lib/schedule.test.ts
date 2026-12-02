import { describe, expect, it } from "vitest";

import { cronToPreset, presetToCron, scheduleLabel, type SchedulePreset } from "./schedule";

const PRESETS: [SchedulePreset, string | null][] = [
  [{ kind: "off" }, null],
  [{ kind: "hourly" }, "0 * * * *"],
  [{ kind: "daily", time: "08:00" }, "0 8 * * *"],
  [{ kind: "daily", time: "23:05" }, "5 23 * * *"],
  [{ kind: "weekdays", time: "07:30" }, "30 7 * * 1-5"],
  [{ kind: "custom", cron: "15 */2 * * *" }, "15 */2 * * *"],
];

describe("presetToCron", () => {
  it.each(PRESETS)("writes %o as %s", (preset, cron) => {
    expect(presetToCron(preset)).toBe(cron);
  });
});

describe("cronToPreset", () => {
  it.each(PRESETS)("reads %o back from %s", (preset, cron) => {
    expect(cronToPreset(cron)).toEqual(preset);
  });

  it.each(["5 * * * *", "0 8 1 * *", "0 8 * 6 *", "0 8 * * 1", "0 8,20 * * *", "0 8 * * MON-FRI"])(
    "keeps %s, which the dialog doesn't offer, as custom",
    (cron) => {
      expect(cronToPreset(cron)).toEqual({ kind: "custom", cron });
    },
  );
});

describe("scheduleLabel", () => {
  it.each([
    ["0 8 * * *", "refreshes daily at 08:00"],
    ["0 * * * *", "refreshes every hour"],
    ["30 7 * * 1-5", "refreshes weekdays at 07:30"],
    ["15 */2 * * *", "refreshes on a custom schedule"],
    [null, "refreshed by hand only"],
  ])("says %s as %s", (cron, label) => {
    expect(scheduleLabel(cron)).toBe(label);
  });
});

import { describe, expect, it } from "vitest";

import { duration, timeAgo } from "./format";

const NOW = new Date("2026-12-20T12:00:00Z");

/** The ISO time `seconds` before NOW, as the API sends it. */
function before(seconds: number): string {
  return new Date(NOW.getTime() - seconds * 1000).toISOString();
}

const MINUTE = 60;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

describe("timeAgo", () => {
  it("says just now under a minute", () => {
    expect(timeAgo(before(20), NOW)).toBe("just now");
  });

  it("says just now for a time slightly ahead of this clock", () => {
    expect(timeAgo(before(-30), NOW)).toBe("just now");
  });

  it("counts minutes under an hour", () => {
    expect(timeAgo(before(MINUTE), NOW)).toBe("1 minute ago");
    expect(timeAgo(before(59 * MINUTE), NOW)).toBe("59 minutes ago");
  });

  it("counts whole hours under a day", () => {
    expect(timeAgo(before(2 * HOUR), NOW)).toBe("2 hours ago");
    expect(timeAgo(before(90 * MINUTE), NOW)).toBe("1 hour ago");
  });

  it("says yesterday, then days, under a week", () => {
    expect(timeAgo(before(DAY), NOW)).toBe("yesterday");
    expect(timeAgo(before(3 * DAY), NOW)).toBe("3 days ago");
  });

  it("counts weeks under a month", () => {
    expect(timeAgo(before(7 * DAY), NOW)).toBe("last week");
    expect(timeAgo(before(15 * DAY), NOW)).toBe("2 weeks ago");
  });

  it("counts months under a year, then years", () => {
    expect(timeAgo(before(45 * DAY), NOW)).toBe("last month");
    expect(timeAgo(before(100 * DAY), NOW)).toBe("3 months ago");
    expect(timeAgo(before(400 * DAY), NOW)).toBe("last year");
  });
});

describe("duration", () => {
  it("shows seconds under a minute", () => {
    expect(duration(30)).toBe("30 s");
  });

  it("shows whole minutes as minutes", () => {
    expect(duration(60)).toBe("1 min");
    expect(duration(300)).toBe("5 min");
  });

  it("keeps seconds when they aren't whole minutes", () => {
    expect(duration(90)).toBe("90 s");
  });
});

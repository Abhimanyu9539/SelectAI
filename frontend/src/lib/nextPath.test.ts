import { describe, expect, it } from "vitest";

import { safeNextPath } from "./nextPath";

describe("safeNextPath", () => {
  it.each(["/s/abc", "/c/123?tab=sql", "/"])("goes back to %s", (path) => {
    expect(safeNextPath(path)).toBe(path);
  });

  it.each([null, "", "s/abc", "https://x", "javascript:alert(1)"])("goes to /ask for %s, which isn't a path here", (next) => {
    expect(safeNextPath(next)).toBe("/ask");
  });

  // A browser reads "\" as "/" and drops tabs and line breaks, so each of these is another site.
  it.each(["//evil.com", "/\\evil.com", "/\t/evil.com", "/\n/evil.com", "/\r\\evil.com"])("goes to /ask for %j, another site", (next) => {
    expect(new URL(next, "http://localhost:3000").hostname).toBe("evil.com");
    expect(safeNextPath(next)).toBe("/ask");
  });
});

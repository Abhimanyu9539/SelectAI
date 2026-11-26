import { describe, expect, it } from "vitest";

import { messageLabel } from "./trace";

describe("messageLabel", () => {
  it("names the tool Select AI used", () => {
    const content = [
      { type: "thinking", thinking: "Count by date.", signature: "x" },
      { type: "tool_use", id: "t1", name: "run_sql", input: { sql: "SELECT 1" } },
    ];
    expect(messageLabel({ position: 2, role: "assistant", content })).toBe("2 · assistant · thinking, run_sql");
  });

  it("gives the type of a part without a name", () => {
    expect(messageLabel({ position: 1, role: "user", content: [{ type: "text", text: "Hi" }] })).toBe("1 · user · text");
  });
});

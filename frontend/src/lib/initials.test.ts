import { describe, expect, it } from "vitest";

import { initials } from "./initials";

describe("initials", () => {
  it("takes the first letter of the first and last name", () => {
    expect(initials("Priya Nair")).toBe("PN");
    expect(initials("Ana Maria de Souza")).toBe("AS");
  });

  it("takes one letter when there is one name", () => {
    expect(initials("Admin")).toBe("A");
  });

  it("ignores extra spaces and case", () => {
    expect(initials("  sam   rao ")).toBe("SR");
  });

  it("is empty for an empty name", () => {
    expect(initials(" ")).toBe("");
  });
});

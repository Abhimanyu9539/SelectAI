import { describe, expect, it } from "vitest";

import { settingsTabs } from "./settingsTabs";

const labels = (role?: "admin" | "staff") => settingsTabs(role).map((tab) => tab.label);

describe("settingsTabs", () => {
  it("shows staff only their own settings", () => {
    expect(labels("staff")).toEqual(["Guardrails", "My account"]);
  });

  it("shows admins every tab", () => {
    expect(labels("admin")).toEqual([
      "Guardrails",
      "My account",
      "Users",
      "Connections",
      "Access",
      "Glossary",
      "Verified examples",
      "Review queue",
    ]);
  });

  it("hides the admin tabs until the role is known", () => {
    expect(labels(undefined)).toEqual(["Guardrails", "My account"]);
  });
});

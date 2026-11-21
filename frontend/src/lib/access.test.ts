import { describe, expect, it } from "vitest";

import { startingRule, withChosen } from "./access";
import type { AccessRow } from "./types";

const row = (fields: Partial<AccessRow>): AccessRow => ({
  id: 1,
  connection_id: "plant_db",
  role: null,
  user_id: null,
  user_email: null,
  allowed_tables: null,
  denied_columns: [],
  scan_limit: 5_000_000,
  ...fields,
});

const admin = row({ id: 1, role: "admin" });
const staff = row({
  id: 2,
  role: "staff",
  allowed_tables: ["mills"],
  denied_columns: ["mills.site"],
  scan_limit: 50_000,
});

describe("withChosen", () => {
  it("is the schema's names when every chosen one is in it", () => {
    expect(withChosen(["coils", "mills"], ["mills"])).toEqual(["coils", "mills"]);
  });

  it("keeps a chosen name the schema no longer has, so it can be removed", () => {
    expect(withChosen(["coils"], ["old_table"])).toEqual(["coils", "old_table"]);
  });
});

describe("startingRule", () => {
  it("copies the role's rule, so a new user rule changes nothing until it is edited", () => {
    expect(startingRule([admin, staff], "staff")).toEqual({
      allowed_tables: ["mills"],
      denied_columns: ["mills.site"],
      scan_limit: 50_000,
    });
  });

  it("starts with no tables when the role has no access", () => {
    expect(startingRule([row({ role: "admin", scan_limit: 7_000 })], "staff")).toEqual({
      allowed_tables: [],
      denied_columns: [],
      scan_limit: 7_000,
    });
  });
});

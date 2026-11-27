import { describe, expect, it } from "vitest";

import { columnsIn, withoutTable } from "./glossary";

const schema = [
  { name: "coil", columns: ["coil_id"] },
  { name: "coil_scrap", columns: ["scrap_id", "scrap_weight_t"] },
  { name: "mills", columns: ["mill_id"] },
];

describe("columnsIn", () => {
  it("offers the columns of the ticked tables only", () => {
    expect(columnsIn(schema, ["coil_scrap", "mills"], [])).toEqual([
      "coil_scrap.scrap_id",
      "coil_scrap.scrap_weight_t",
      "mills.mill_id",
    ]);
  });

  it("keeps a chosen column the schema no longer has, so it can be removed", () => {
    expect(columnsIn(schema, ["mills"], ["mills.old_name"])).toEqual(["mills.mill_id", "mills.old_name"]);
  });
});

describe("withoutTable", () => {
  it("drops the table's columns, and not those of a table whose name starts the same", () => {
    expect(withoutTable(["coil.coil_id", "coil_scrap.scrap_id"], "coil")).toEqual(["coil_scrap.scrap_id"]);
  });
});

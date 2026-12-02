import { describe, expect, it } from "vitest";

import { groupByFolder } from "./dashboards";

const dashboard = (name: string, folder: string) => ({ name, folder });

describe("groupByFolder", () => {
  it("keeps the API's order, with the dashboards in no folder last", () => {
    const loose = dashboard("Scratch", "");
    const review = dashboard("Plant daily review", "Production");
    const shifts = dashboard("Shifts", "Production");
    const claims = dashboard("Claims", "Quality");

    expect(groupByFolder([loose, review, shifts, claims])).toEqual([
      { folder: "Production", dashboards: [review, shifts] },
      { folder: "Quality", dashboards: [claims] },
      { folder: "No folder", dashboards: [loose] },
    ]);
  });

  it("gives no groups without dashboards", () => {
    expect(groupByFolder([])).toEqual([]);
  });
});

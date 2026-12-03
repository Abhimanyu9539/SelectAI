import { describe, expect, it } from "vitest";

import { approvalMessage, humanRows } from "./approvalText";

describe("humanRows", () => {
  it.each([
    [48_213_000, "48 million"],
    [10_000_000, "10 million"],
    [9_960_000, "10 million"],
    [5_000_000, "5 million"],
    [1_250_000, "1.3 million"],
    [950_000, "950,000"],
    [1_000, "1,000"],
  ])("writes %d as %s", (rows, text) => {
    expect(humanRows(rows)).toBe(text);
  });
});

describe("approvalMessage", () => {
  const detail = { rows_scanned_estimate: 48_213_000, scan_limit: 5_000_000 };

  it("asks the owner to approve it, over their own limit", () => {
    expect(approvalMessage(detail, { isOwner: true, canApprove: true }, "Pat Lee")).toBe(
      "This report reads about 48 million rows, over your 5 million row limit. Approve it once and it will refresh with the rest of the dashboard.",
    );
  });

  it("tells a viewer who can approve it", () => {
    expect(approvalMessage(detail, { isOwner: false, canApprove: false }, "Pat Lee")).toBe(
      "This report reads about 48 million rows, over Pat Lee's 5 million row limit. Waiting for Pat Lee or an admin to approve it.",
    );
  });

  it("asks an admin to approve it, over the owner's limit", () => {
    expect(approvalMessage(detail, { isOwner: false, canApprove: true }, "Pat Lee")).toBe(
      "This report reads about 48 million rows, over Pat Lee's 5 million row limit. Approve it once and it will refresh with the rest of the dashboard.",
    );
  });
});

// What a report over its owner's scan limit says while it waits for approval.

import type { RunApproval } from "./types";

/** A row count that is quick to read: 48213000 -> "48 million", 1250000 -> "1.3 million", 950000 -> "950,000". */
export function humanRows(n: number): string {
  if (n < 1_000_000) {
    return n.toLocaleString("en-US");
  }
  const millions = (n / 1_000_000).toLocaleString("en-US", { maximumFractionDigits: n < 10_000_000 ? 1 : 0 });
  return `${millions} million`;
}

/** Why the report waits, and who can let it run. The limit is the owner's, whoever is looking. */
export function approvalMessage(
  detail: Pick<RunApproval, "rows_scanned_estimate" | "scan_limit">,
  viewer: { isOwner: boolean; canApprove: boolean },
  ownerName: string,
): string {
  const rows = humanRows(detail.rows_scanned_estimate);
  const limit = `${viewer.isOwner ? "your" : `${ownerName}'s`} ${humanRows(detail.scan_limit)} row limit`;
  const next = viewer.canApprove
    ? "Approve it once and it will refresh with the rest of the dashboard."
    : `Waiting for ${ownerName} or an admin to approve it.`;
  return `This report reads about ${rows} rows, over ${limit}. ${next}`;
}

import type { AccessRow, Role } from "./types";

type Rule = Pick<AccessRow, "allowed_tables" | "denied_columns" | "scan_limit">;

/** The names to offer: the schema's, plus chosen ones it no longer has, so those can still be removed. */
export function withChosen(known: string[], chosen: string[]): string[] {
  return [...new Set([...known, ...chosen])];
}

/**
 * What a new rule starts with. It copies the role's rule, so nothing changes until the admin edits it.
 * When the role has no access, it starts with no tables.
 */
export function startingRule(rows: AccessRow[], role: Role): Rule {
  const rule = rows.find((row) => row.role === role);
  if (rule) {
    return {
      allowed_tables: rule.allowed_tables,
      denied_columns: rule.denied_columns,
      scan_limit: rule.scan_limit,
    };
  }
  // Every connection has an admin row, and the rows come with it first.
  return { allowed_tables: [], denied_columns: [], scan_limit: rows[0].scan_limit };
}

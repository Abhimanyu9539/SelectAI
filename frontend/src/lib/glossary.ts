// Which columns the glossary form offers and keeps. Columns are "table.column".

import { withChosen } from "./access";
import type { SchemaTable } from "./types";

/** The columns to offer: those of the ticked tables, plus chosen ones the schema no longer has. */
export function columnsIn(schema: SchemaTable[], tables: string[], chosen: string[]): string[] {
  const known = schema
    .filter((table) => tables.includes(table.name))
    .flatMap((table) => table.columns.map((column) => `${table.name}.${column}`));
  return withChosen(known, chosen);
}

/** The chosen columns once a table is unticked. */
export function withoutTable(columns: string[], table: string): string[] {
  return columns.filter((column) => !column.startsWith(`${table}.`));
}

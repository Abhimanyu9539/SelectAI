"use client";

import {
  createColumnHelper,
  createPaginatedRowModel,
  rowPaginationFeature,
  tableFeatures,
  useTable,
} from "@tanstack/react-table";
import { useMemo } from "react";

import { Button } from "@/components/ui/button";
import { ApiError, useResult, type ResultUrl } from "@/lib/api";
import type { QueryResult, ResultColumn, ResultValue } from "@/lib/types";
import { cn } from "@/lib/utils";

const PAGE_SIZE = 25;
const EXPIRED = "This result has expired. Ask the question again.";

const features = tableFeatures({ rowPaginationFeature, paginatedRowModel: createPaginatedRowModel() });
const helper = createColumnHelper<typeof features, ResultValue[]>();
const initialState = { pagination: { pageIndex: 0, pageSize: PAGE_SIZE } };

/** The rows behind an answer, 25 to a page. In a panel, which has the frame and the row count, they scroll inside it. */
export function ResultTable({
  resultId,
  resultUrl,
  inPanel = false,
}: {
  resultId: string;
  resultUrl?: ResultUrl;
  inPanel?: boolean;
}) {
  const result = useResult(resultId, resultUrl);

  if (result.isPending) {
    return <p className={cn("text-sm text-muted-foreground", inPanel && "p-4")}>Loading the result…</p>;
  }
  if (result.error) {
    const expired = result.error instanceof ApiError && result.error.status === 404;
    return (
      <p className={cn("rounded-xl border bg-muted/50 px-4 py-3 text-sm text-muted-foreground", inPanel && "mx-4 mb-4")}>
        {expired ? EXPIRED : `Couldn't load the result: ${result.error.message}`}
      </p>
    );
  }
  return <Grid result={result.data} inPanel={inPanel} />;
}

/** How many rows a result has, in words. */
export function rowCount(result: QueryResult) {
  const total = result.rows.length;
  return result.truncated ? "Showing the first 1,000 rows" : `${total.toLocaleString()} ${total === 1 ? "row" : "rows"}`;
}

function Grid({ result, inPanel }: { result: QueryResult; inPanel: boolean }) {
  // Ids by position: column names can repeat or be blank.
  const columns = useMemo(
    () => helper.columns(result.columns.map((_, i) => helper.accessor((row) => row[i], { id: String(i) }))),
    [result.columns],
  );
  const table = useTable({ features, columns, data: result.rows, initialState });
  const total = result.rows.length;
  const { pageIndex } = table.state.pagination;
  const first = pageIndex * PAGE_SIZE + 1;
  const last = Math.min(first + PAGE_SIZE - 1, total);

  return (
    <section aria-label="Result" className={cn(inPanel && "flex h-full flex-col")}>
      {!inPanel && (
        <div className="mb-2 flex items-baseline justify-between gap-4 text-sm">
          <h3 className="font-medium">Result</h3>
          <p className="text-muted-foreground">{rowCount(result)}</p>
        </div>
      )}
      <div className={inPanel ? "min-h-0 flex-1 overflow-auto border-t" : "overflow-x-auto rounded-xl border"}>
        <table className="w-full text-sm">
          <thead className={cn("text-xs text-muted-foreground", inPanel ? "sticky top-0 bg-muted" : "bg-muted/60")}>
            <tr>
              {result.columns.map((column, i) => (
                <th key={i} scope="col" className={cn("px-4 py-2.5 font-medium whitespace-nowrap", align(column))}>
                  {column.name}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {table.getRowModel().rows.map((row) => (
              <tr key={row.id} className="border-t">
                {row.getAllCells().map((cell) => {
                  const column = result.columns[Number(cell.column.id)];
                  return (
                    <td key={cell.id} className={cn("px-4 py-2.5", align(column))}>
                      <Value value={cell.getValue() as ResultValue} column={column} />
                    </td>
                  );
                })}
              </tr>
            ))}
            {total === 0 && (
              <tr className="border-t">
                <td colSpan={result.columns.length || 1} className="px-4 py-6 text-center text-muted-foreground">
                  The query returned no rows.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      {table.getPageCount() > 1 && (
        <div
          className={cn(
            "flex items-center justify-end gap-3 text-sm text-muted-foreground",
            inPanel ? "border-t px-3 py-1.5" : "mt-3",
          )}
        >
          <span>
            Rows {first.toLocaleString()}–{last.toLocaleString()} of {total.toLocaleString()}
          </span>
          <Button variant="outline" size="sm" onClick={() => table.previousPage()} disabled={!table.getCanPreviousPage()}>
            Previous
          </Button>
          <Button variant="outline" size="sm" onClick={() => table.nextPage()} disabled={!table.getCanNextPage()}>
            Next
          </Button>
        </div>
      )}
    </section>
  );
}

function align(column: ResultColumn) {
  return column.type === "number" ? "text-right tabular-nums" : "text-left";
}

function Value({ value, column }: { value: ResultValue; column: ResultColumn }) {
  if (value === null) {
    return <span className="text-muted-foreground">—</span>;
  }
  if (column.type === "number" && typeof value === "number") {
    return value.toLocaleString();
  }
  return String(value);
}

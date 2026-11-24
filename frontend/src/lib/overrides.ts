// What the user changed on a turn's answer, on top of what Select AI answered.

import { chartOrDefault } from "./chartSettings";
import type { AnswerSpec, ChartSpec, ResultColumn } from "./types";

/** One turn's entry in a conversation's `overrides`. sql is only there for admins. */
export type TurnOverride = {
  chart?: ChartSpec;
  result_id?: string;
  sql?: string;
  sql_edited?: boolean;
};

/** The chart to show: the saved one, or else Select AI's pick. */
export function effectiveChart(answer: AnswerSpec | undefined, o?: TurnOverride): ChartSpec | null {
  return o?.chart ?? answer?.chart ?? null;
}

/**
 * The chart to draw for the result on screen. After an SQL edit, Select AI's pick loses its highlight, as the note was
 * written for the other result, and a chart that doesn't fit the new columns gives way to a first one.
 */
export function chartFor(
  answer: AnswerSpec | undefined,
  o: TurnOverride | undefined,
  columns: ResultColumn[],
): ChartSpec | null {
  const chart = effectiveChart(answer, o);
  if (!isSqlEdited(o)) {
    return chart;
  }
  return chartOrDefault(o?.chart ?? (chart && { ...chart, highlight: null }), columns);
}

/** The result to show: the edited query's, or else the answer's. */
export function effectiveResultId(answer: AnswerSpec | undefined, o?: TurnOverride): string | null {
  return o?.result_id ?? answer?.result_id ?? null;
}

export function isSqlEdited(o?: TurnOverride): boolean {
  return o?.sql_edited ?? false;
}

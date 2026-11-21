// What the user changed on a turn's answer, on top of what Select AI answered.

import type { AnswerSpec, ChartSpec } from "./types";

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

/** The result to show: the edited query's, or else the answer's. */
export function effectiveResultId(answer: AnswerSpec | undefined, o?: TurnOverride): string | null {
  return o?.result_id ?? answer?.result_id ?? null;
}

export function isSqlEdited(o?: TurnOverride): boolean {
  return o?.sql_edited ?? false;
}

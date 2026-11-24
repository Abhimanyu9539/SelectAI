// The shapes the backend sends. Field names match the API's JSON exactly.

import type { TurnOverride } from "./overrides";

export type Role = "admin" | "staff";

export type User = {
  id: string;
  email: string;
  name: string;
  role: Role;
};

/** A user as admins see them, from GET /api/users. */
export type ManagedUser = User & {
  is_active: boolean;
  created_at: string;
};

/** One database's scan limit for the signed-in user. my_limit is null when they haven't picked one. */
export type ScanLimit = {
  connection_id: string;
  name: string;
  ceiling: number;
  my_limit: number | null;
  effective: number;
};

/** GET and PUT /api/settings/guardrails. */
export type Guardrails = {
  fixed: {
    row_cap: number;
    normal_timeout_s: number;
    approved_timeout_s: number;
    preview_rows: number;
  };
  connections: ScanLimit[];
};

export type Connection = {
  id: string;
  name: string;
  engine: string;
  status: string;
  table_count: number;
  suggestions: string[];
};

/** A connection as admins see it: GET /api/connections adds these two for them. */
export type AdminConnection = Connection & {
  last_synced_at: string | null;
  rows_per_second: number | null;
};

/** One table of GET /api/connections/{id}/schema. */
export type SchemaTable = {
  name: string;
  columns: string[];
};

/** What a role, or one user, may see on a connection. Exactly one of role and user_id is set. */
export type AccessRow = {
  id: number;
  connection_id: string;
  role: Role | null;
  user_id: string | null;
  user_email: string | null;
  /** null means all tables. */
  allowed_tables: string[] | null;
  /** "table.column" */
  denied_columns: string[];
  /** The ceiling: a user's own limit can't go above it. */
  scan_limit: number;
};

export type ConversationStatus =
  | "running"
  | "awaiting_clarification"
  | "awaiting_approval"
  | "answered"
  | "failed";

export type ConversationSummary = {
  id: string;
  title: string | null;
  connection_id: string;
  status: ConversationStatus;
  updated_at: string;
};

export type StreamEvent = {
  seq: number;
  type: string;
  payload: Record<string, unknown>;
};

export type ConversationDetail = {
  id: string;
  title: string | null;
  connection_id: string;
  status: ConversationStatus;
  turn: number;
  error: string | null;
  /** What the user changed on each answer, by turn number. */
  overrides: Record<string, TurnOverride>;
  events: StreamEvent[];
};

export type SeriesSpec = {
  column: string;
  label: string;
  style: "solid" | "dashed";
};

export type HighlightSpec = {
  rule: "lowest y" | "highest y" | "last point";
  column: string;
  note: string;
};

export type ChartSpec = {
  type: "line" | "bar" | "area" | "table" | "kpi";
  title: string;
  x: string | null;
  y: SeriesSpec[];
  split_by: string | null;
  y_unit: string | null;
  highlight: HighlightSpec | null;
  reason: string;
};

export type AnswerSpec = {
  title: string;
  answer: string;
  result_id: string | null;
  chart: ChartSpec | null;
  follow_ups: string[];
  tables_used: string[];
};

/** The query behind an answer, from answer.completed. Staff get it without sql. */
export type QueryDetails = {
  sql?: string;
  rows_scanned_estimate: number | null;
  rows_returned: number | null;
  truncated: boolean;
  duration_s: number | null;
};

export type ResultColumn = {
  name: string;
  type: "number" | "text" | "date" | "datetime" | "boolean";
};

export type ResultValue = null | boolean | number | string;

/** GET /api/results/{id}. */
export type QueryResult = {
  result_id: string;
  columns: ResultColumn[];
  rows: ResultValue[][];
  truncated: boolean;
};

/** A query run without the agent, from a saved query or an SQL edit. */
export type RunView = {
  status: "ok" | "needs_approval" | "rejected" | "timeout" | "error" | "running";
  reason: string | null;
  result_id: string | null;
  rows_returned: number | null;
  truncated: boolean;
  duration_s: number | null;
  /** Set when status is needs_approval. */
  approval: RunApproval | null;
};

/** What to know before giving the go-ahead for a large query. */
export type RunApproval = {
  rows_scanned_estimate: number;
  scan_limit: number;
  estimated_time: string;
  tables: string[];
};

/** GET /api/saved-queries. Staff get it without sql. */
export type SavedQuery = {
  id: string;
  connection_id: string;
  question: string;
  sql?: string;
  chart_spec: ChartSpec | null;
  created_at: string;
  updated_at: string;
};

/** One answered question of a shared conversation, with what the owner changed on it. */
export type SharedTurn = {
  turn: number;
  question: string;
  answer: string;
  result_id: string | null;
  chart: ChartSpec | null;
  sql_edited: boolean;
  query: QueryDetails | null;
};

/** GET /api/shared/{token}. */
export type SharedConversation = {
  title: string;
  connection_name: string;
  owner_name: string;
  turns: SharedTurn[];
};

/** POST /api/conversations/{id}/resume: an option or a typed reply to a clarify, or a go-ahead decision. */
export type ResumeReply = {
  choice?: string | null;
  typed_reply?: string | null;
  decision?: "run" | "narrower" | "cancel" | null;
};

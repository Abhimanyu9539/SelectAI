// The shapes the backend sends. Field names match the API's JSON exactly.

import type { CompletedAnswer } from "./events";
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
  /** What the latest answer shows. null while there is no answer. */
  kind: "chart" | "table" | null;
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
  /** The user's own rating of each answer, by turn number. */
  feedback: Record<string, Rating>;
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

/** One of GET /api/dashboards: the user's own, and those shared with them. */
export type DashboardSummary = {
  id: string;
  name: string;
  /** "" means no folder. */
  folder: string;
  connection_id: string;
  connection_name: string;
  owner_name: string;
  is_owner: boolean;
  report_count: number;
  last_refreshed_at: string | null;
  /** 5-field cron. null means it is only refreshed by hand. */
  schedule: string | null;
};

/** A dashboard as POST, PATCH and GET /api/dashboards/{id} return it. */
export type DashboardView = Omit<DashboardSummary, "report_count"> & {
  can_approve: boolean;
  next_refresh_at: string | null;
  insights_on: boolean;
  reports: ReportView[];
};

/** One report of a dashboard, with how its latest refresh went. Staff get it without sql. */
export type ReportView = {
  id: string;
  name: string;
  chart_spec: ChartSpec | null;
  /** The chart of the saved query behind it, to go back to. */
  saved_chart_spec: ChartSpec | null;
  /** In cells of the 12-column grid. */
  grid: { x: number; y: number; w: number; h: number };
  refresh_mode: "with_dashboard" | "manual";
  /** The result it shows. A refresh that didn't end well leaves the previous one. */
  last_result_id: string | null;
  last_refreshed_at: string | null;
  insight: string | null;
  source_question: string;
  comment_count: number;
  sql?: string;
} & (
  | { status: "new" | "ok"; status_detail: null }
  // While it refreshes, status_detail is still the last refresh's.
  | { status: "refreshing"; status_detail: object | null }
  | { status: "failed"; status_detail: { reason: string } }
  | { status: "needs_approval"; status_detail: RunApproval }
);

/** One of GET /api/dashboards/{id}/shares: someone the dashboard is shared with. */
export type SharedWith = { user_id: string; name: string; email: string };

/** One of GET /api/users/lookup: someone to share with. */
export type FoundUser = { id: string; name: string; email: string };

/** One of GET /api/reports/{id}/comments, oldest first. */
export type ReportComment = {
  id: string;
  user_name: string;
  body: string;
  created_at: string;
  mine: boolean;
  /** Its author can, and the dashboard's owner. */
  can_delete: boolean;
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

export type Rating = "up" | "down";

/** One rated answer in the review queue, from GET /api/feedback. */
export type Feedback = {
  id: string;
  conversation_id: string;
  turn: number;
  rating: Rating;
  comment: string | null;
  status: "open" | "resolved";
  user_name: string;
  connection_id: string;
  question: string;
  created_at: string;
};

/** GET /api/feedback/{id}. */
export type FeedbackDetail = Feedback & {
  answer: CompletedAnswer | null;
  trace: Trace;
  /** Who resolved it, and their note. Only there once it is resolved. */
  resolved?: { by: string; note: string };
};

/** Everything stored about a conversation, with every one of its turns. */
export type Trace = {
  events: (StreamEvent & { turn: number })[];
  messages: TraceMessage[];
  runs: TraceRun[];
};

/** A message to the model or back from it, as it was sent. */
export type TraceMessage = {
  position: number;
  role: string;
  content: { type: string; name?: string; [field: string]: unknown }[];
};

/** A query that was checked or run. A check has no rows or duration. */
export type TraceRun = {
  id: string;
  created_at: string;
  status: string;
  sql: string;
  final_sql: string | null;
  tables: string[];
  rows_scanned_estimate: number | null;
  rows_returned: number | null;
  duration_s: number | null;
  error: string | null;
};

/** One business term, from GET /api/glossary. */
export type GlossaryTerm = {
  term: string;
  meanings: GlossaryMeaning[];
};

export type GlossaryMeaning = {
  id: number;
  label: string;
  detail: string;
  tables: string[];
  /** "table.column" */
  columns: string[];
  sql_snippet: string | null;
};

/** GET /api/verified-examples. */
export type VerifiedExample = {
  id: number;
  connection_id: string;
  question: string;
  sql: string;
  tables: string[];
  source: "feedback" | "saved_query" | "manual";
  /** A user's id. */
  approved_by: string;
  created_at: string;
};

/** POST /api/conversations/{id}/resume: an option or a typed reply to a clarify, or a go-ahead decision. */
export type ResumeReply = {
  choice?: string | null;
  typed_reply?: string | null;
  decision?: "run" | "narrower" | "cancel" | null;
};

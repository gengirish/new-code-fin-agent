/**
 * Short, human messages for failed runs (QA D5).
 *
 * `analysis_runs.error_message` holds the raw exception text: a full Pydantic
 * traceback or "Error code: 403 Forbidden". The list shows one short line;
 * the raw text stays available to admins behind a Details toggle.
 */

export type RunErrorKind =
  | "authorization"
  | "validation"
  | "rate_limit"
  | "model_unavailable"
  | "timeout"
  | "data_source"
  | "unknown";

const RULES: readonly [RunErrorKind, RegExp][] = [
  ["authorization", /\b(401|403)\b|forbidden|unauthori[sz]ed|permission denied|invalid api key/i],
  ["validation", /validation error|field required|validationerror|outputparser|json decode/i],
  ["rate_limit", /\b429\b|rate.?limit|quota|too many requests/i],
  ["model_unavailable", /\b(404|410)\b|not.?found|decommissioned|deprecated model|retired/i],
  ["timeout", /time(d)? ?out|deadline exceeded/i],
  ["data_source", /yahoo|yfinance|sec edgar|ingestion|no price data/i],
];

const MESSAGES: Record<RunErrorKind, string> = {
  authorization: "Run failed — authorization error",
  validation: "Run failed — model output validation",
  rate_limit: "Run failed — provider rate limit",
  model_unavailable: "Run failed — model unavailable",
  timeout: "Run failed — timed out",
  data_source: "Run failed — market data source error",
  unknown: "Run failed — unexpected error",
};

export function classifyRunError(raw: string | null | undefined): RunErrorKind {
  const text = raw ?? "";
  for (const [kind, pattern] of RULES) {
    if (pattern.test(text)) return kind;
  }
  return "unknown";
}

export function runErrorSummary(raw: string | null | undefined): string {
  return MESSAGES[classifyRunError(raw)];
}

export const RUNS_PAGE_SIZE = 20;

/** "141 runs in your org · 6 completed" from the API's per-status counts. */
export function runCountsLabel(statusCounts: Record<string, number> | undefined): string | null {
  if (!statusCounts) return null;
  const all = Object.values(statusCounts).reduce((sum, n) => sum + n, 0);
  if (all === 0) return null;
  const completed = statusCounts.completed ?? 0;
  return `${all} run${all === 1 ? "" : "s"} in your org · ${completed} completed`;
}

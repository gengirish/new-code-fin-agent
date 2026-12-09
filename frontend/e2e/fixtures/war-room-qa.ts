/**
 * Mocked War Room API for the Phase 3 specs (D5, D6, D14) and the QA screenshot
 * script. Mirrors the 09/12/2026 QA shapes: a Pydantic traceback and a 403 among
 * failed runs, and a completed run whose steps carry their own completed_at.
 */
import type { Page } from "@playwright/test";

export const API = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").trim();
export const RUN_ID = "ed3483aa-44fa-49db-b419-a1d0e3727775";

export const PYDANTIC_TRACE =
  "3 validation errors for RiskCommitteeOutput\nstance\n  Field required [type=missing]\n" +
  "assessment\n  Field required [type=missing]\nclaims\n  Field required [type=missing]";

const run = (i: number, status: string, extra: Record<string, unknown> = {}) => ({
  id: `00000000-0000-4000-8000-${String(i).padStart(12, "0")}`,
  ticker_symbol: i % 2 ? "MSFT" : "TATASTEEL",
  status,
  mode: "live",
  conviction: status === "completed" ? 0.68 : null,
  cost_usd: 0.12,
  error_message: null,
  started_at: new Date(Date.UTC(2026, 11, 9, 2, 0) - i * 3_600_000).toISOString(),
  completed_at: null,
  confidence_band: null,
  aggregate_credibility: null,
  contradictions: [],
  credibility_scores: {},
  data_quality: {},
  ...extra,
});

// 25 non-failed runs (two pages of 20) and 3 failed ones.
const visible = Array.from({ length: 25 }, (_, i) =>
  run(i, i % 5 === 0 ? "awaiting_review" : "completed"),
);
const failed = [
  run(100, "failed", { error_message: PYDANTIC_TRACE }),
  run(101, "failed", { error_message: "Error code: 403 Forbidden" }),
  run(102, "failed", { error_message: "Error code: 403 Forbidden" }),
];
const statusCounts = {
  completed: visible.filter((r) => r.status === "completed").length,
  awaiting_review: visible.filter((r) => r.status === "awaiting_review").length,
  failed: failed.length,
};

const STEPS = ["fundamentals_analyst", "sentiment_analyst", "news_analyst", "technical_analyst"];
export const STEP_TIMES_UTC = [
  "2026-12-09T02:00:03+00:00",
  "2026-12-09T02:00:41+00:00",
  "2026-12-09T02:01:15+00:00",
  null, // a step without completed_at renders "—"
];
export const STEP_TIMES_IST = ["07:30:03", "07:30:41", "07:31:15", "—"];

export const runDetail = run(1, "completed", {
  id: RUN_ID,
  ticker_symbol: "MSFT",
  conviction: 0.68,
  confidence_band: "low",
  completed_at: "2026-12-09T02:05:00Z",
});

// Sent out of order, with UUID ids whose digit prefixes used to parse as epoch ms.
const timeline = [
  ...[2, 0, 3, 1].map((i) => ({
    id: `${1234567 + i}8-0000-4000-8000-00000000000${i}`,
    type: "agent_step",
    agent: STEPS[i],
    step_order: i + 1,
    status: "completed",
    completed_at: STEP_TIMES_UTC[i],
    transcript: `${STEPS[i]} summary`,
  })),
  { type: "run_complete", status: "completed", conviction: 0.68 },
];

export type MockOptions = { role?: "admin" | "viewer" };

export async function mockWarRoomApi(page: Page, { role = "admin" }: MockOptions = {}) {
  await page.route(`${API}/**`, (route) => {
    const url = new URL(route.request().url());
    const path = url.pathname;
    const json = (body: unknown) => route.fulfill({ json: body });
    if (path === "/api/v1/auth/me")
      return json({
        user_id: "u1",
        org_id: "o1",
        org_name: "fin-org-01",
        email: "pm@fund.test",
        role,
        clerk_org_id: "org_1",
      });
    if (path === "/api/v1/analysis/runs") {
      const includeFailed = url.searchParams.get("include_failed") !== "false";
      const rows = includeFailed ? [...visible, ...failed] : visible;
      const limit = Number(url.searchParams.get("limit") ?? 50);
      const offset = Number(url.searchParams.get("offset") ?? 0);
      return json({
        items: rows.slice(offset, offset + limit),
        total: rows.length,
        limit,
        offset,
        status_counts: statusCounts,
      });
    }
    if (path === `/api/v1/analysis/runs/${RUN_ID}`) return json(runDetail);
    if (path === `/api/v1/analysis/runs/${RUN_ID}/timeline`) return json(timeline);
    if (path === `/api/v1/analysis/runs/${RUN_ID}/claims`) return json([]);
    if (path === "/api/v1/journal/decisions")
      return json({ items: [], total: 0, limit: 50, offset: 0 });
    return route.fulfill({ status: 404, json: { detail: "not mocked" } });
  });
}

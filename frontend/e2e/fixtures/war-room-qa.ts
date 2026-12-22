/**
 * Mocked War Room API for the Phase 3 specs (D5, D6, D14) and the QA screenshot
 * script. Mirrors the 09/12/2026 QA shapes: a Pydantic traceback and a 403 among
 * failed runs, and a completed run whose steps carry their own completed_at.
 */
import type { Page } from "@playwright/test";

export const API = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").trim();
export const RUN_ID = "ed3483aa-44fa-49db-b419-a1d0e3727775";
/** Awaiting review: no PM conviction yet, but the trust node already set a band. */
export const PENDING_RUN_ID = "16179977-66c3-4fde-b701-3eea30a2014e";

export const PYDANTIC_TRACE =
  "3 validation errors for RiskCommitteeOutput\nstance\n  Field required [type=missing]\n" +
  "assessment\n  Field required [type=missing]\nclaims\n  Field required [type=missing]";

const run = (i: number, status: string, extra: Record<string, unknown> = {}) => ({
  id: `00000000-0000-4000-8000-${String(i + 100).padStart(12, "0")}`,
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
  run(-3, "failed", { error_message: PYDANTIC_TRACE }),
  run(-2, "failed", { error_message: "Error code: 403 Forbidden" }),
  run(-1, "failed", { error_message: "Error code: 403 Forbidden" }),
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

export const pendingRunDetail = run(2, "awaiting_review", {
  id: PENDING_RUN_ID,
  ticker_symbol: "MSFT",
  conviction: null,
  confidence_band: "medium",
});

const EV = ["aaaaaaaa-0000-4000-8000-000000000001", "aaaaaaaa-0000-4000-8000-000000000002"];
/** A cited claim, a claim whose only ref is a sanitizer fallback, and one with none. */
export const claims = [
  {
    id: "c1",
    agent: "fundamentals_analyst",
    text: "Azure revenue grew 33% year on year, ahead of guidance.",
    stance: "bullish",
    confidence: 0.8,
    evidence_ids: EV,
    evidence_fallback: false,
  },
  {
    id: "c2",
    agent: "bear_researcher",
    text: "Capex guidance implies free cash flow compression through FY27.",
    stance: "bearish",
    confidence: 0.6,
    evidence_ids: [EV[0]],
    evidence_fallback: true,
  },
  {
    id: "c3",
    agent: "risk_aggressive",
    text: "Position sizing can stay at full weight given momentum.",
    stance: "bullish",
    confidence: 0.5,
    evidence_ids: [],
    evidence_fallback: false,
  },
];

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

// Explicit CORS headers. Specs must also block service workers (see the specs):
// requests the app's service worker re-issues cannot be routed.
const APP_ORIGIN = new URL(process.env.PLAYWRIGHT_BASE_URL ?? "http://localhost:3000").origin;
const CORS = {
  "access-control-allow-origin": APP_ORIGIN,
  "access-control-allow-credentials": "true",
  "access-control-allow-headers": "authorization, content-type, accept",
  "access-control-allow-methods": "GET, POST, PATCH, DELETE, OPTIONS",
  "cache-control": "no-store",
};

export type MockOptions = { role?: "admin" | "viewer" };

export async function mockWarRoomApi(page: Page, { role = "admin" }: MockOptions = {}) {
  await page.route(`${API}/**`, (route) => {
    const url = new URL(route.request().url());
    const path = url.pathname;
    if (route.request().method() === "OPTIONS")
      return route.fulfill({ status: 204, headers: CORS });
    const json = (body: unknown) => route.fulfill({ json: body, headers: CORS });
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
      // Newest first, as the API orders them: the failed runs are the latest.
      const rows = includeFailed ? [...failed, ...visible] : visible;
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
    if (path === `/api/v1/analysis/runs/${RUN_ID}/claims`) return json(claims);
    if (path === `/api/v1/analysis/runs/${PENDING_RUN_ID}`) return json(pendingRunDetail);
    if (path === `/api/v1/analysis/runs/${PENDING_RUN_ID}/timeline`)
      return json([
        ...timeline.filter((e) => e.type === "agent_step"),
        {
          type: "awaiting_review",
          status: "awaiting_review",
          run_id: PENDING_RUN_ID,
          confidence_band: "medium",
        },
      ]);
    if (path === `/api/v1/analysis/runs/${PENDING_RUN_ID}/claims`) return json(claims);
    if (path === `/api/v1/analysis/runs/${PENDING_RUN_ID}/interrupt`)
      return json({
        run_id: PENDING_RUN_ID,
        status: "awaiting_review",
        pending_nodes: ["portfolio_manager"],
        awaiting_review: true,
        ticker: "MSFT",
        trade_date: "2026-12-09",
        draft_decision: { action: "BUY", confidence: 0.68 },
        risk_assessment: "Moderate concentration risk.",
        bull_thesis: "Azure growth re-accelerates.",
        bear_thesis: "Capex compresses free cash flow.",
        claims_preview: [],
        claim_count: 3,
      });
    if (path === "/api/v1/journal/decisions")
      return json({ items: [], total: 0, limit: 50, offset: 0 });
    return route.fulfill({ status: 404, json: { detail: "not mocked" }, headers: CORS });
  });
}

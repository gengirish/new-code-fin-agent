/**
 * Mocked journal API for the D1/D13 regression spec and the QA screenshot
 * script: TATASTEEL with a no-benchmark 1w outcome, a scored 1m hit and a
 * stub-sourced 3m outcome, sent out of horizon order. The thesis is the cut
 * HITL composite (D4) with full bull_case / bear_case alongside.
 */
import type { Page } from "@playwright/test";

export const API = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").trim();
export const DECISION_ID = "8c764f28-097a-481a-951b-39b176db7d0d";
export const BULL_CASE =
  "Steel cycle upturn creates a favorable setup: domestic demand from infrastructure spend, " +
  "improving spreads and deleveraging support a re-rating over the next two quarters.";
export const BEAR_CASE =
  "Valuation unjustified by disclosed margins: European operations remain loss-making and " +
  "coking coal costs could compress spreads faster than guidance assumes.";

const outcome = (horizon: string, extra: Record<string, unknown>) => ({
  id: `o-${horizon}`,
  horizon,
  realized_return: 0.08,
  benchmark_return: 0.02,
  benchmark_symbol: "SPY",
  was_correct: true,
  result: "correct",
  unscored_reason: null,
  returns_source: "price_series",
  measured_at: "2026-11-08T02:00:00Z",
  ...extra,
});

export const detail = {
  decision: {
    id: DECISION_ID,
    analysis_run_id: "16179977-66c3-4fde-b701-3eea30a2014e",
    ticker: "TATASTEEL",
    action: "buy",
    conviction: 0.68,
    // What the HITL path stored before the D4 fix: bull and bear cut mid-word.
    thesis_summary:
      "Bull case: Steel cycle upturn creates a favorabl\n\nBear case: Valuation unjustified by discl",
    dissent_summary: "Input costs.",
    decided_at: "2026-11-01T02:00:00Z",
    shipped_to: null,
    shipped_at: null,
    created_at: "2026-11-01T02:00:00Z",
  },
  // Deliberately out of order: the API used to send 1m, 1w, 3m.
  outcomes: [
    outcome("1m", {}),
    outcome("1w", {
      realized_return: 0.1,
      benchmark_return: null,
      was_correct: false,
      result: "unscored",
      unscored_reason: "no_benchmark_data",
    }),
    outcome("3m", {
      was_correct: false,
      result: "unscored",
      unscored_reason: "stub_data",
      returns_source: "stub",
    }),
  ],
  lesson: null,
  bull_case: BULL_CASE,
  bear_case: BEAR_CASE,
};

export const calibration = {
  hit_rate: 1,
  total_outcomes: 3,
  scored_outcomes: 1,
  unscored_outcomes: 2,
  correct_outcomes: 1,
  by_horizon: { "1m": 1 },
  rolling_30d_accuracy: null,
};

export async function mockApi(page: Page) {
  await page.route(`${API}/**`, (route) => {
    const path = new URL(route.request().url()).pathname;
    const json = (body: unknown) => route.fulfill({ json: body });
    if (path === `/api/v1/journal/decisions/${DECISION_ID}`) return json(detail);
    if (path === "/api/v1/journal/decisions")
      return json({ items: [detail], total: 1, limit: 50, offset: 0 });
    if (path === "/api/v1/journal/calibration") return json(calibration);
    return route.fulfill({ status: 404, json: { detail: "not mocked" } });
  });
}

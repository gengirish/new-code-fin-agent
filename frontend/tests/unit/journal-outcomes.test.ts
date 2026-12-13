/**
 * D1 / D13: journal outcome parsing and display (Zod schemas + helpers).
 * Run: npm run test:unit
 */
import assert from "node:assert/strict";
import { test } from "node:test";

import { formatRate, formatReturn, outcomeLabel, sortByHorizon } from "../../lib/outcomes.ts";
import { CalibrationSchema, DecisionDetailSchema } from "../../lib/schemas.ts";

const base = {
  decision: {
    id: "d1",
    analysis_run_id: "r1",
    ticker: "TATASTEEL",
    action: "buy",
    conviction: 0.68,
    thesis_summary: "t",
    dissent_summary: "",
    decided_at: "2026-11-01T02:00:00Z",
    created_at: "2026-11-01T02:00:00Z",
  },
  lesson: null,
};

function outcome(horizon: string, extra: Record<string, unknown>) {
  return {
    id: `o-${horizon}`,
    horizon,
    realized_return: 0.1,
    benchmark_return: 0.01,
    was_correct: true,
    returns_source: "price_series",
    measured_at: "2026-11-08T02:00:00Z",
    ...extra,
  };
}

test("TATASTEEL: null benchmark renders as 'No benchmark data' and '—', never 0.0% / Miss", () => {
  const detail = DecisionDetailSchema.parse({
    ...base,
    outcomes: [
      outcome("1w", {
        benchmark_return: null,
        was_correct: false,
        result: "unscored",
        unscored_reason: "no_benchmark_data",
      }),
    ],
  });
  const [o] = detail.outcomes;
  assert.equal(o.result, "unscored");
  assert.equal(formatReturn(o.benchmark_return), "—");
  assert.equal(formatReturn(o.realized_return), "10.0%");
  assert.equal(outcomeLabel(o.result, o.unscored_reason), "No benchmark data");
});

test("older API without `result`: missing benchmark or stub source derives unscored", () => {
  const detail = DecisionDetailSchema.parse({
    ...base,
    outcomes: [
      outcome("1w", { benchmark_return: null, was_correct: false }),
      outcome("1m", { was_correct: false }),
      outcome("3m", { returns_source: "stub" }),
    ],
  });
  assert.deepEqual(
    detail.outcomes.map((o) => [o.horizon, o.result, o.unscored_reason ?? null]),
    [
      ["1w", "unscored", "no_benchmark_data"],
      ["1m", "miss", null],
      ["3m", "unscored", "stub_data"],
    ],
  );
});

test("D13: outcomes are sorted 1w, 1m, 3m whatever order the API sends", () => {
  const detail = DecisionDetailSchema.parse({
    ...base,
    outcomes: [outcome("1m", {}), outcome("3m", {}), outcome("1w", {})],
  });
  assert.deepEqual(
    detail.outcomes.map((o) => o.horizon),
    ["1w", "1m", "3m"],
  );
  assert.deepEqual(
    sortByHorizon([{ horizon: "6m" }, { horizon: "1m" }, { horizon: "1w" }]).map((h) => h.horizon),
    ["1w", "1m", "6m"],
  );
});

test("calibration: null rates render '—'; by_horizon arrives in duration order", () => {
  const cal = CalibrationSchema.parse({
    hit_rate: null,
    total_outcomes: 2,
    scored_outcomes: 0,
    unscored_outcomes: 2,
    correct_outcomes: 0,
    by_horizon: { "3m": 0.5, "1w": 1, "1m": 0 },
    rolling_30d_accuracy: null,
  });
  assert.equal(formatRate(cal.hit_rate), "—");
  assert.equal(formatRate(cal.rolling_30d), "—");
  assert.deepEqual(
    cal.by_horizon.map((h) => h.horizon),
    ["1w", "1m", "3m"],
  );
});

test("schema rejects a malformed payload instead of rendering garbage", () => {
  assert.throws(() =>
    DecisionDetailSchema.parse({ ...base, outcomes: [outcome("1w", { result: "maybe" })] }),
  );
});

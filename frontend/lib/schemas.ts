/**
 * Zod schemas for API boundaries. Parse every response we render from, so a
 * shape change fails loudly here instead of rendering "NaN%" or "0.0%".
 *
 * Journal outcomes: the API sends `result` (correct / miss / unscored). Older
 * API builds only send `was_correct`; those parse with a derived `result` so
 * the frontend can ship before the backend.
 */
import { z } from "zod";

import { sortByHorizon } from "./outcomes.ts";

export const OutcomeResultSchema = z.enum(["correct", "miss", "unscored"]);
export const UnscoredReasonSchema = z.enum(["no_benchmark_data", "no_return_data", "stub_data"]);

const finiteOrNull = z
  .number()
  .nullable()
  .transform((value) => (value != null && Number.isFinite(value) ? value : null));

export const DecisionOutcomeSchema = z
  .object({
    id: z.string(),
    horizon: z.string(),
    realized_return: finiteOrNull,
    benchmark_return: finiteOrNull,
    benchmark_symbol: z.string().nullish(),
    was_correct: z.boolean(),
    result: OutcomeResultSchema.optional(),
    unscored_reason: UnscoredReasonSchema.nullish(),
    returns_source: z.enum(["price_series", "stub"]).nullish(),
    measured_at: z.string(),
  })
  .transform((o) => {
    if (o.result) return { ...o, result: o.result };
    const missing = o.realized_return == null || o.benchmark_return == null;
    const stub = o.returns_source === "stub";
    return {
      ...o,
      result: missing || stub ? ("unscored" as const) : o.was_correct ? ("correct" as const) : ("miss" as const),
      unscored_reason:
        o.unscored_reason ??
        (stub ? ("stub_data" as const) : o.benchmark_return == null ? ("no_benchmark_data" as const) : o.realized_return == null ? ("no_return_data" as const) : null),
    };
  });

export const DecisionLessonSchema = z.object({
  id: z.string(),
  text: z.string(),
  embedding_source: z.enum(["google", "stub"]).nullish(),
  created_at: z.string(),
});

export const DecisionSummarySchema = z.object({
  id: z.string(),
  analysis_run_id: z.string(),
  ticker: z.string(),
  action: z.string(),
  conviction: z.number(),
  thesis_summary: z.string(),
  dissent_summary: z.string(),
  decided_at: z.string(),
  shipped_to: z.enum(["ic", "client", "internal"]).nullish(),
  shipped_at: z.string().nullish(),
  // Null when a human approved; "autopilot_auto_approved" etc. otherwise (QA D9).
  finalization_source: z.string().nullish(),
  created_at: z.string(),
});

export const DecisionDetailSchema = z.object({
  decision: DecisionSummarySchema,
  outcomes: z.array(DecisionOutcomeSchema).transform(sortByHorizon),
  lesson: DecisionLessonSchema.nullable(),
  bull_case: z.string().nullish().transform((v) => v ?? null),
  bear_case: z.string().nullish().transform((v) => v ?? null),
});

export const DecisionListResponseSchema = z.object({
  items: z.array(DecisionDetailSchema),
  total: z.number().int(),
  limit: z.number().int(),
  offset: z.number().int(),
});

export const CalibrationSchema = z
  .object({
    hit_rate: finiteOrNull,
    total_outcomes: z.number().int(),
    scored_outcomes: z.number().int().optional(),
    unscored_outcomes: z.number().int().optional(),
    correct_outcomes: z.number().int(),
    by_horizon: z.record(z.string(), z.number()),
    rolling_30d_accuracy: finiteOrNull.optional(),
    // Decisions no human approved: their own cohort, excluded from every rate (QA D9).
    auto_approved: z
      .object({
        hit_rate: finiteOrNull,
        total_outcomes: z.number().int(),
        scored_outcomes: z.number().int(),
        correct_outcomes: z.number().int(),
      })
      .nullish(),
  })
  .transform((c) => ({
    hit_rate: c.hit_rate,
    total_outcomes: c.total_outcomes,
    scored_outcomes: c.scored_outcomes ?? c.total_outcomes,
    unscored_outcomes: c.unscored_outcomes ?? 0,
    correct_outcomes: c.correct_outcomes,
    by_horizon: sortByHorizon(Object.entries(c.by_horizon).map(([horizon, rate]) => ({ horizon, rate }))),
    rolling_30d: c.rolling_30d_accuracy ?? null,
    auto_approved: c.auto_approved ?? null,
  }));

/**
 * One /timeline event. Loose: unknown keys pass through so a newer API does not
 * break the War Room. `completed_at` must be a string or null (QA D6).
 */
export const RunTimelineEventSchema = z.looseObject({
  id: z.string().nullish(),
  type: z.string(),
  agent: z.string().nullish(),
  step_order: z.number().int().nullish(),
  status: z.string().nullish(),
  completed_at: z.string().nullish(),
});
export const RunTimelineSchema = z.array(RunTimelineEventSchema);

export type OutcomeResult = z.infer<typeof OutcomeResultSchema>;
export type UnscoredReason = z.infer<typeof UnscoredReasonSchema>;
export type DecisionOutcome = z.output<typeof DecisionOutcomeSchema>;
export type DecisionLesson = z.output<typeof DecisionLessonSchema>;
export type DecisionSummary = z.output<typeof DecisionSummarySchema>;
export type DecisionDetail = z.output<typeof DecisionDetailSchema>;
export type DecisionListResponse = z.output<typeof DecisionListResponseSchema>;
export type Calibration = z.output<typeof CalibrationSchema>;

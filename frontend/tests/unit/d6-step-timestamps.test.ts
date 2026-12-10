/**
 * D6 repro (QA 09/12/2026): War Room step timestamps.
 *
 * Run: npm run test:unit  (node --test, native TS type stripping; TZ pinned to UTC
 * so the result does not depend on the machine's zone).
 *
 * Fixed in Phase 3: the step feed renders each step's own `completed_at`.
 */
import assert from "node:assert/strict";
import { test } from "node:test";

import { RunTimelineSchema } from "../../lib/schemas.ts";
import {
  formatStepTimeIST,
  parseStepTimestamp,
  sortStepsByOrder,
  stepTimeLabel,
} from "../../lib/step-time.ts";
import { formatEventTime, parseStreamTimestamp } from "../../lib/utils.ts";

// Real /timeline event ids are agent_step UUIDs, not Redis stream ids.
const UUID_WITH_DIGIT_PREFIX = "12345678-0000-4000-8000-000000000000";
const UUID_WITH_SHORT_DIGIT_PREFIX = "123abcde-0000-4000-8000-000000000000";

test("Redis stream ids still parse (guard, must stay green)", () => {
  const d = parseStreamTimestamp("1765245600000-0");
  assert.equal(d?.toISOString(), "2025-12-09T02:00:00.000Z");
});

test("a UUID is not read as epoch milliseconds", () => {
    assert.equal(parseStreamTimestamp(UUID_WITH_SHORT_DIGIT_PREFIX), null);
    assert.equal(parseStreamTimestamp(UUID_WITH_DIGIT_PREFIX), null);
});

test("step times render in IST, 24-hour HH:mm:ss", () => {
  assert.equal(formatEventTime(new Date("2026-12-09T02:00:00Z")), "07:30:00");
  assert.equal(formatStepTimeIST(new Date("2026-12-09T13:05:09Z")), "18:35:09");
});

test("a step shows its own completed_at, never a missing or date-only value", () => {
  assert.equal(stepTimeLabel({ completed_at: "2026-12-09T02:00:03+00:00" }), "07:30:03");
  assert.equal(stepTimeLabel({ completed_at: "2026-12-09T02:00:03.123456Z" }), "07:30:03");
  // A date-only value used to render as 05:30:00 IST (00:00 UTC).
  assert.equal(stepTimeLabel({ completed_at: "2026-12-09" }), "—");
  assert.equal(stepTimeLabel({ completed_at: null }), "—");
  assert.equal(stepTimeLabel({}), "—");
  assert.equal(parseStepTimestamp("not a date"), null);
});

test("steps sort by execution order, whatever order they arrive in", () => {
  const steps = [{ step_order: 3 }, { step_order: 1 }, {}, { step_order: 2 }];
  assert.deepEqual(
    sortStepsByOrder(steps).map((s) => s.step_order),
    [1, 2, 3, undefined],
  );
});

test("timeline schema accepts completed_at and rejects a non-string one", () => {
  const ok = RunTimelineSchema.parse([
    { id: "s1", type: "agent_step", step_order: 1, completed_at: "2026-12-09T02:00:00Z", extra: 1 },
    { type: "run_complete", conviction: 0.68 },
  ]);
  assert.equal(ok[0]?.completed_at, "2026-12-09T02:00:00Z");
  assert.throws(() => RunTimelineSchema.parse([{ type: "agent_step", completed_at: 123 }]));
});

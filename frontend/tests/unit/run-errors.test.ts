/**
 * QA D5/D12: failed runs show one short message; counts say what they count.
 */
import assert from "node:assert/strict";
import { test } from "node:test";

import { classifyRunError, runCountsLabel, runErrorSummary } from "../../lib/run-errors.ts";

const PYDANTIC_TRACE = `3 validation errors for RiskCommitteeOutput
stance
  Field required [type=missing, input_value={...}, input_type=dict]
assessment
  Field required [type=missing]
claims
  Field required [type=missing]`;

test("D5: the two errors from the QA pass get short human messages", () => {
  assert.equal(runErrorSummary("Error code: 403 Forbidden"), "Run failed — authorization error");
  assert.equal(runErrorSummary(PYDANTIC_TRACE), "Run failed — model output validation");
});

test("D5: other common failures are classified; anything else is generic", () => {
  assert.equal(classifyRunError("Error code: 429 - rate_limit_exceeded"), "rate_limit");
  assert.equal(classifyRunError("Error code: 410 model decommissioned"), "model_unavailable");
  assert.equal(classifyRunError("ReadTimeout: timed out"), "timeout");
  assert.equal(classifyRunError("boom"), "unknown");
  assert.equal(runErrorSummary(null), "Run failed — unexpected error");
});

test("D12: the War Room count names every run and the completed subset", () => {
  assert.equal(
    runCountsLabel({ completed: 6, failed: 29, awaiting_review: 106 }),
    "141 runs in your org · 6 completed",
  );
  assert.equal(runCountsLabel({ completed: 1 }), "1 run in your org · 1 completed");
  assert.equal(runCountsLabel({}), null);
  assert.equal(runCountsLabel(undefined), null);
});

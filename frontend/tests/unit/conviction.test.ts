/** QA D14: conviction and evidence-quality labels come from one mapping. */
import assert from "node:assert/strict";
import { test } from "node:test";

import { convictionDisplay, convictionLabel } from "../../lib/conviction.ts";

test("D14: a pending decision shows '—' and no band, never 0% with a band", () => {
  const d = convictionDisplay(null, "medium");
  assert.equal(d.pending, true);
  assert.equal(d.percent, "—");
  assert.equal(d.evidence, null);
  assert.equal(convictionDisplay(undefined, "high").evidence, null);
  assert.equal(convictionDisplay(Number.NaN, "high").percent, "—");
});

test("D14: 68% reads as moderate conviction next to evidence quality, not a 'confidence band'", () => {
  const d = convictionDisplay(0.68, "LOW");
  assert.equal(d.pending, false);
  assert.equal(d.percent, "68%");
  assert.equal(d.label, "Moderate conviction");
  assert.deepEqual(d.evidence, { band: "low", label: "Low evidence quality" });
});

test("D14: conviction thresholds", () => {
  assert.equal(convictionLabel(0.75), "High conviction");
  assert.equal(convictionLabel(0.5), "Moderate conviction");
  assert.equal(convictionLabel(0.25), "Low conviction");
  assert.equal(convictionLabel(0.1), "Uncertain");
  assert.equal(convictionDisplay(0.4, "bogus").evidence, null);
});

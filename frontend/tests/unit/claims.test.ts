/**
 * QA D2/D3 client helpers: claim dedupe and honest evidence coverage.
 */
import assert from "node:assert/strict";
import { test } from "node:test";

import { evidenceCoverage, uniqueClaims } from "../../lib/claims.ts";

const claim = (id: string, text: string, refs: string[] = ["e1"]) => ({
  id,
  agent: "bull_researcher",
  text,
  stance: "bullish",
  confidence: 0.7,
  evidence_ids: refs,
});

test("D3: duplicate claims collapse by id and by natural key", () => {
  const rows = [
    claim("a", "Cloud growth re-accelerates"),
    claim("a", "Cloud growth re-accelerates"), // same id twice (refetch race)
    claim("b", "cloud growth  re-accelerates "), // same claim, second DB row
    claim("c", "Capex weighs on FCF"),
  ];
  assert.deepEqual(
    uniqueClaims(rows).map((c) => c.id),
    ["a", "c"],
  );
});

test("D2: coverage counts claims with at least one evidence ref", () => {
  const rows = [claim("a", "x"), claim("b", "y", []), claim("c", "z", [])];
  assert.deepEqual(evidenceCoverage(rows), { withEvidence: 1, total: 3 });
  assert.deepEqual(evidenceCoverage([]), { withEvidence: 0, total: 0 });
});

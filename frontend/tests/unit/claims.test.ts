/**
 * QA D2/D3 client helpers: claim dedupe and honest evidence coverage.
 */
import assert from "node:assert/strict";
import { test } from "node:test";

import { evidenceCoverage, evidenceRefLabel, uniqueClaims } from "../../lib/claims.ts";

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

test("D2: coverage counts cited, fallback and unreferenced claims separately", () => {
  const rows = [
    claim("a", "x"),
    { ...claim("b", "y"), evidence_fallback: true },
    claim("c", "z", []),
  ];
  assert.deepEqual(evidenceCoverage(rows), { cited: 1, fallback: 1, none: 1, total: 3 });
  assert.deepEqual(evidenceCoverage([]), { cited: 0, fallback: 0, none: 0, total: 0 });
});

test("D2: a fallback ref is labelled as such, never as a citation", () => {
  assert.equal(evidenceRefLabel(claim("a", "x")), "1 evidence ref");
  assert.equal(evidenceRefLabel(claim("a", "x", ["e1", "e2"])), "2 evidence refs");
  assert.equal(evidenceRefLabel({ ...claim("a", "x"), evidence_fallback: true }), "1 fallback ref");
  assert.equal(evidenceRefLabel(claim("a", "x", [])), "0 evidence refs");
});

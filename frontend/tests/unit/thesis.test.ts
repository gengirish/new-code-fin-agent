/**
 * QA D4 client helper: full bull/bear paragraphs instead of the cut composite thesis.
 */
import assert from "node:assert/strict";
import { test } from "node:test";

import { thesisSections } from "../../lib/thesis.ts";

test("D4: composite thesis is replaced by full bull and bear cases", () => {
  const cut = "Bull case: creates a favorabl\n\nBear case: unjustified by discl";
  const sections = thesisSections(cut, "Full bull text.", "Full bear text.");
  assert.deepEqual(sections, {
    summary: null,
    bull: "Full bull text.",
    bear: "Full bear text.",
  });
});

test("D4: an older API without bull_case still splits the composite", () => {
  const sections = thesisSections("Bull case: up\n\nBear case: down", null, null);
  assert.deepEqual(sections, { summary: null, bull: "up", bear: "down" });
});

test("D4: a plain PM thesis is shown as the summary", () => {
  assert.deepEqual(thesisSections("Buy on margin recovery.", null, null), {
    summary: "Buy on margin recovery.",
    bull: null,
    bear: null,
  });
});

/** QA D7: a count renders only after its fetch has resolved. */
import assert from "node:assert/strict";
import { test } from "node:test";

import { countLabel } from "../../lib/loading.ts";

test("D7: no count while loading or after an error, never '0'", () => {
  assert.equal(countLabel({ isSuccess: false }, 0, "ticker", "tickers"), null);
});

test("D7: counts after success, including a real zero", () => {
  assert.equal(countLabel({ isSuccess: true }, 0, "ticker", "tickers"), "0 tickers");
  assert.equal(countLabel({ isSuccess: true }, 1, "ticker", "tickers"), "1 ticker");
  assert.equal(
    countLabel({ isSuccess: true }, 17, "recorded thesis", "recorded theses"),
    "17 recorded theses",
  );
});

/** QA D16: ticker input validation. */
import assert from "node:assert/strict";
import { test } from "node:test";

import { TICKER_PATTERN, checkTicker, normalizeTickerInput } from "../../lib/ticker.ts";

test("D16: real tickers pass, uppercased and trimmed", () => {
  for (const t of ["MSFT", "BRK.B", "TATASTEEL.NS", "M&M", "BAJAJ-AUTO", "500325.BO"]) {
    assert.deepEqual(checkTicker(t), { ok: true, ticker: t });
  }
  assert.deepEqual(checkTicker(" msft "), { ok: true, ticker: "MSFT" });
});

test("D16: empty and invalid input is rejected with a message", () => {
  assert.deepEqual(checkTicker(""), { ok: false, message: "Enter a ticker symbol" });
  assert.equal(checkTicker("   ").ok, false);
  assert.equal(checkTicker("MS FT").ok, false);
  assert.equal(checkTicker("AAPL;DROP").ok, false);
  assert.equal(checkTicker("A".repeat(21)).ok, false);
});

test("D16: typing is normalised to uppercase without spaces", () => {
  assert.equal(normalizeTickerInput("brk.b "), "BRK.B");
});

test("D16: the HTML pattern attribute matches the Zod rule", () => {
  const html = new RegExp(`^(?:${TICKER_PATTERN})$`, "v");
  assert.ok(html.test("TATASTEEL.NS"));
  assert.ok(!html.test("tata steel"));
});

/** QA D11: env values are trimmed at read time. */
import assert from "node:assert/strict";
import { test } from "node:test";

import { envUrl, envValue } from "../../lib/env.ts";

test("D11: a trailing CRLF no longer ends up inside the docs URL", () => {
  const base = envUrl("https://new-code-fin-api.fly.dev\r\n", "http://localhost:8000");
  assert.equal(`${base}/api/docs`, "https://new-code-fin-api.fly.dev/api/docs");
});

test("D11: trailing slashes and blanks are handled", () => {
  assert.equal(envUrl("https://api.example.com/ ", "x"), "https://api.example.com");
  assert.equal(envUrl("   ", "http://localhost:8000"), "http://localhost:8000");
  assert.equal(envUrl(undefined, "http://localhost:8000"), "http://localhost:8000");
});

test("D11: plain values are trimmed; blank means unset", () => {
  assert.equal(envValue(" phc_123\n"), "phc_123");
  assert.equal(envValue("\r\n"), undefined);
  assert.equal(envValue(undefined, "hello@quorum.research"), "hello@quorum.research");
});

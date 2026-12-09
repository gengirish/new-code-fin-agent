/**
 * D6 repro (QA 09/12/2026): War Room step timestamps.
 *
 * Run: npm run test:unit  (node --test, native TS type stripping; TZ pinned to UTC
 * so the result does not depend on the machine's zone).
 *
 * Tests marked `todo` encode the correct behaviour and fail while the defect
 * exists; node reports them without failing the run. Drop `todo` when fixed.
 */
import assert from "node:assert/strict";
import { test } from "node:test";

import { formatEventTime, parseStreamTimestamp } from "../../lib/utils.ts";

// Real /timeline event ids are agent_step UUIDs, not Redis stream ids.
const UUID_WITH_DIGIT_PREFIX = "12345678-0000-4000-8000-000000000000";
const UUID_WITH_SHORT_DIGIT_PREFIX = "123abcde-0000-4000-8000-000000000000";

test("Redis stream ids still parse (guard, must stay green)", () => {
  const d = parseStreamTimestamp("1765245600000-0");
  assert.equal(d?.toISOString(), "2025-12-09T02:00:00.000Z");
});

test(
  "a UUID is not read as epoch milliseconds",
  { todo: "D6: parseInt('123abcde…') → 123 ms → 1970-01-01 05:30:00 IST" },
  () => {
    assert.equal(parseStreamTimestamp(UUID_WITH_SHORT_DIGIT_PREFIX), null);
    assert.equal(parseStreamTimestamp(UUID_WITH_DIGIT_PREFIX), null);
  },
);

test(
  "step times render in IST, 24-hour HH:mm:ss",
  { todo: "D6: toLocaleTimeString(undefined) uses the viewer's locale and zone" },
  () => {
    assert.equal(formatEventTime(new Date("2026-12-09T02:00:00Z")), "07:30:00");
  },
);

/**
 * QA D9 (a): machine approvals are labelled as such, never as a human review.
 */
import assert from "node:assert/strict";
import { test } from "node:test";

import {
  approvalBadgeText,
  approvalSentence,
  formatDateTimeIST,
  isMachineApproved,
} from "../../lib/approval.ts";

test("D9: only machine finalization sources get a badge", () => {
  assert.equal(approvalBadgeText("autopilot_auto_approved"), "Auto-approved");
  assert.equal(approvalBadgeText("stub_auto_approved"), "Auto-approved (stub)");
  assert.equal(approvalBadgeText(null), null);
  assert.equal(approvalBadgeText("track_record_auto"), null);
  assert.equal(isMachineApproved("autopilot_auto_approved"), true);
  assert.equal(isMachineApproved(undefined), false);
});

test("D9: the run sentence says how long it waited and that nobody reviewed it", () => {
  const text = approvalSentence({ kind: "autopilot_auto_approved", hours_waited: 25.3 });
  assert.match(text ?? "", /^Auto-approved after 25\.3 h\./);
  assert.match(text ?? "", /No one reviewed/);
  assert.match(approvalSentence({ kind: "stub_auto_approved" }) ?? "", /stub mode/);
  assert.equal(approvalSentence(null), null);
});

test("D9: due time renders DD/MM/YYYY HH:mm in IST", () => {
  assert.equal(formatDateTimeIST("2026-12-11T01:45:00Z"), "11/12/2026 07:15 IST");
  assert.equal(formatDateTimeIST(null), "—");
});

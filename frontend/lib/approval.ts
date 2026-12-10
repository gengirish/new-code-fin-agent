/**
 * QA D9 (a): how a decision was approved when no human did. Mirrors
 * quorum/domain/approval.py. A missing value means a person approved it.
 */

export const AUTOPILOT_AUTO_APPROVED = "autopilot_auto_approved";
export const STUB_AUTO_APPROVED = "stub_auto_approved";

export interface RunApproval {
  kind: string;
  hours_waited?: number | null;
  window_hours?: number | null;
  approved_at?: string | null;
}

export function isMachineApproved(source: string | null | undefined): boolean {
  return source === AUTOPILOT_AUTO_APPROVED || source === STUB_AUTO_APPROVED;
}

/** Short badge text for a decision's finalization_source; null for human approvals. */
export function approvalBadgeText(source: string | null | undefined): string | null {
  if (source === AUTOPILOT_AUTO_APPROVED) return "Auto-approved";
  if (source === STUB_AUTO_APPROVED) return "Auto-approved (stub)";
  return null;
}

/** One sentence for the run page; null when a human approved. */
export function approvalSentence(approval: RunApproval | null | undefined): string | null {
  if (!approval) return null;
  if (approval.kind === AUTOPILOT_AUTO_APPROVED) {
    const hours = approval.hours_waited;
    const after = typeof hours === "number" ? ` after ${formatHours(hours)}` : "";
    return `Auto-approved${after}. No one reviewed this run, so the portfolio manager's own decision was recorded.`;
  }
  if (approval.kind === STUB_AUTO_APPROVED) {
    return "Auto-approved in stub mode. No human reviewed this decision.";
  }
  return null;
}

export function formatHours(hours: number): string {
  return `${Number.isInteger(hours) ? hours : hours.toFixed(1)} h`;
}

/** DD/MM/YYYY HH:mm in IST, 24-hour clock. */
export function formatDateTimeIST(iso: string | null | undefined): string {
  if (!iso) return "—";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "—";
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Asia/Kolkata",
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(date);
  const get = (type: string) => parts.find((p) => p.type === type)?.value ?? "";
  return `${get("day")}/${get("month")}/${get("year")} ${get("hour")}:${get("minute")} IST`;
}

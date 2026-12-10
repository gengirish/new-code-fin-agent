import { Bot, Clock } from "lucide-react";

import { approvalSentence, formatDateTimeIST } from "@/lib/approval";
import type { AnalysisRun } from "@/lib/types";

/**
 * QA D9 (a): says when a run was auto-approved, or when an autopilot run still
 * awaiting review will be. Renders nothing for ordinary human-reviewed runs.
 */
export function RunApprovalBanner({ run }: { run: AnalysisRun | undefined }) {
  if (!run) return null;
  const sentence = approvalSentence(run.approval);
  if (sentence) {
    return (
      <div
        data-testid="run-auto-approved-banner"
        role="status"
        className="flex items-start gap-3 rounded-xl border border-warning/30 bg-warning/8 px-5 py-4 shadow-panel"
      >
        <Bot className="mt-0.5 h-4 w-4 shrink-0 text-warning" aria-hidden />
        <p className="text-sm leading-relaxed text-warning/90">{sentence}</p>
      </div>
    );
  }
  if (run.status === "awaiting_review" && run.auto_approve_at) {
    return (
      <div
        data-testid="run-auto-approve-pending"
        role="status"
        className="flex items-start gap-3 rounded-xl border border-border/60 bg-surface-raised/40 px-5 py-4"
      >
        <Clock className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground" aria-hidden />
        <p className="text-sm leading-relaxed text-muted-foreground">
          Autopilot run. If nobody reviews it, the portfolio manager&apos;s decision will be
          auto-approved at {formatDateTimeIST(run.auto_approve_at)}.
        </p>
      </div>
    );
  }
  return null;
}

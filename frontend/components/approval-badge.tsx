import { Bot } from "lucide-react";

import { approvalBadgeText } from "@/lib/approval";

/** Pill shown on decisions no human approved (QA D9). Renders nothing otherwise. */
export function ApprovalBadge({ source }: { source?: string | null }) {
  const text = approvalBadgeText(source);
  if (!text) return null;
  return (
    <span
      data-testid="auto-approved-badge"
      title="No human reviewed this decision before it was recorded."
      className="inline-flex items-center gap-1 rounded-full bg-warning/12 px-2 py-0.5 text-[11px] font-medium text-warning ring-1 ring-inset ring-warning/30"
    >
      <Bot className="h-3 w-3" aria-hidden />
      {text}
    </span>
  );
}

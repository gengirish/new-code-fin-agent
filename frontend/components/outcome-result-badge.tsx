import { outcomeLabel, outcomeTone } from "@/lib/outcomes";
import type { OutcomeResult, UnscoredReason } from "@/lib/types";
import { cn } from "@/lib/utils";

const TONE_CLASSES = {
  success: "bg-success/10 text-success ring-success/25",
  destructive: "bg-destructive/10 text-destructive ring-destructive/25",
  muted: "bg-surface-raised text-muted-foreground ring-border/60",
} as const;

const UNSCORED_TITLES: Record<UnscoredReason, string> = {
  no_benchmark_data: "No benchmark price for this window — not counted in the hit rate.",
  no_return_data: "No price for this ticker in this window — not counted in the hit rate.",
  stub_data: "Returns are synthetic, not measured — not counted in the hit rate.",
};

/** Correct / Miss / unscored reason. Unscored outcomes never read as a miss. */
export function OutcomeResultBadge({
  result,
  reason,
}: {
  result: OutcomeResult;
  reason?: UnscoredReason | null;
}) {
  return (
    <span
      data-testid="outcome-result"
      data-result={result}
      title={result === "unscored" ? UNSCORED_TITLES[reason ?? "no_benchmark_data"] : undefined}
      className={cn(
        "inline-flex rounded-full px-2.5 py-0.5 text-[11px] font-medium uppercase tracking-wide ring-1",
        TONE_CLASSES[outcomeTone(result)],
      )}
    >
      {outcomeLabel(result, reason)}
    </span>
  );
}

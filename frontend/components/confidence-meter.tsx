import { convictionDisplay } from "@/lib/conviction";
import { cn } from "@/lib/utils";

interface ConfidenceMeterProps {
  conviction: number | null | undefined;
  confidenceBand?: string | null;
  className?: string;
}

function bandColor(band: string): string {
  if (band === "high") return "text-success";
  if (band === "medium") return "text-warning";
  if (band === "low") return "text-destructive";
  return "text-muted-foreground";
}

export function ConfidenceMeter({
  conviction,
  confidenceBand,
  className,
}: ConfidenceMeterProps) {
  // One mapping for both labels; nothing but "—" while the decision is pending (QA D14).
  const display = convictionDisplay(conviction, confidenceBand);
  const pct = display.pending ? 0 : Math.round(display.fraction * 100);

  return (
    <div
      className={cn(
        "rounded-xl border border-border/60 bg-surface-raised/90 p-5 shadow-panel backdrop-blur-sm",
        className,
      )}
    >
      <div className="mb-3 flex items-baseline justify-between gap-3">
        <span className="text-[11px] font-medium uppercase tracking-[0.14em] text-muted-foreground">
          Conviction
        </span>
        <span
          data-testid="run-conviction"
          className="font-display text-3xl font-medium tabular-nums text-foreground"
        >
          {display.percent}
        </span>
      </div>
      <div className="relative h-2.5 overflow-hidden rounded-full bg-border/60">
        <div
          className="absolute inset-y-0 left-0 rounded-full bg-gradient-to-r from-accent/80 to-accent shadow-glow transition-all duration-700 ease-out"
          style={{ width: `${pct}%` }}
        />
      </div>
      <p className="mt-3 text-xs text-muted-foreground" data-testid="run-conviction-label">
        {display.label}
      </p>
      {display.evidence && (
        <p
          data-testid="confidence-band"
          title="From source credibility and contradictions between agents; describes the evidence, not the decision."
          className={cn("mt-2 text-xs font-medium", bandColor(display.evidence.band))}
        >
          {display.evidence.label}
        </p>
      )}
    </div>
  );
}

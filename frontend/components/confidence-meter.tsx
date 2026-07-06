import { cn } from "@/lib/utils";

interface ConfidenceMeterProps {
  conviction: number | null | undefined;
  className?: string;
}

function labelFor(conviction: number): string {
  if (conviction >= 0.75) return "High conviction";
  if (conviction >= 0.5) return "Moderate";
  if (conviction >= 0.25) return "Low";
  return "Uncertain";
}

export function ConfidenceMeter({ conviction, className }: ConfidenceMeterProps) {
  const value = conviction ?? 0;
  const pct = Math.round(Math.min(1, Math.max(0, value)) * 100);

  return (
    <div
      className={cn(
        "rounded-xl border border-border/60 bg-surface-raised/90 p-5 shadow-panel backdrop-blur-sm",
        className,
      )}
    >
      <div className="mb-3 flex items-baseline justify-between">
        <span className="text-[11px] font-medium uppercase tracking-[0.14em] text-muted-foreground">
          Conviction
        </span>
        <span data-testid="run-conviction" className="font-display text-3xl font-medium tabular-nums text-foreground">
          {pct}%
        </span>
      </div>
      <div className="relative h-2.5 overflow-hidden rounded-full bg-border/60">
        <div
          className="absolute inset-y-0 left-0 rounded-full bg-gradient-to-r from-accent/80 to-accent shadow-glow transition-all duration-700 ease-out"
          style={{ width: `${pct}%` }}
        />
      </div>
      <p className="mt-3 text-xs text-muted-foreground">
        {conviction == null ? "Awaiting portfolio manager decision…" : labelFor(value)}
      </p>
    </div>
  );
}

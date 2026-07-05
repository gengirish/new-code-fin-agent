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
    <div className={cn("rounded-lg border border-border bg-surface p-4", className)}>
      <div className="mb-2 flex items-baseline justify-between">
        <span className="text-sm text-muted-foreground">Conviction</span>
        <span className="text-2xl font-semibold tabular-nums">{pct}%</span>
      </div>
      <div className="h-2 overflow-hidden rounded-full bg-border">
        <div
          className="h-full rounded-full bg-accent transition-all duration-500"
          style={{ width: `${pct}%` }}
        />
      </div>
      <p className="mt-2 text-xs text-muted-foreground">
        {conviction == null ? "Awaiting portfolio manager decision…" : labelFor(value)}
      </p>
    </div>
  );
}

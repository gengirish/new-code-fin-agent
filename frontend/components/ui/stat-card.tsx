import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

interface StatCardProps {
  label: string;
  value: string;
  hint?: string;
  icon?: React.ReactNode;
  className?: string;
  /** Show a skeleton instead of the value until the data has loaded. */
  loading?: boolean;
}

export function StatCard({ label, value, hint, icon, className, loading }: StatCardProps) {
  return (
    <div
      className={cn(
        "rounded-xl border border-border/60 bg-surface-raised/80 p-5 shadow-panel backdrop-blur-sm",
        className,
      )}
    >
      <div className="flex items-center justify-between gap-2">
        <p className="text-[11px] font-medium uppercase tracking-[0.14em] text-muted-foreground">
          {label}
        </p>
        {icon}
      </div>
      <p className="mt-2 font-display text-3xl font-medium tabular-nums tracking-tight text-foreground">
        {loading ? <Skeleton className="h-8 w-20 align-middle" /> : value}
      </p>
      {hint && !loading && <p className="mt-1 text-xs text-muted-foreground">{hint}</p>}
      {loading && <Skeleton className="mt-2 h-3 w-32" />}
    </div>
  );
}

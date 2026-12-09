import { cn } from "@/lib/utils";

/** Neutral placeholder block shown while data loads (QA D7). */
export function Skeleton({ className, ...props }: React.HTMLAttributes<HTMLSpanElement>) {
  return (
    <span
      aria-hidden="true"
      data-testid="skeleton"
      className={cn("inline-block animate-pulse rounded-md bg-muted-foreground/15", className)}
      {...props}
    />
  );
}

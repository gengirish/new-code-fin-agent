import { cn } from "@/lib/utils";

interface PanelProps {
  children: React.ReactNode;
  className?: string;
  padding?: boolean;
  "data-testid"?: string;
}

export function Panel({ children, className, padding = true, "data-testid": testId }: PanelProps) {
  return (
    <div
      data-testid={testId}
      className={cn(
        "rounded-xl border border-border/80 bg-surface shadow-panel",
        padding && "p-5",
        className,
      )}
    >
      {children}
    </div>
  );
}

interface PanelHeaderProps {
  title: string;
  description?: string;
  action?: React.ReactNode;
}

export function PanelHeader({ title, description, action }: PanelHeaderProps) {
  return (
    <div className="mb-4 flex items-start justify-between gap-4 border-b border-border/60 pb-4">
      <div>
        <h2 className="font-display text-lg font-medium tracking-tight text-foreground">
          {title}
        </h2>
        {description && (
          <p className="mt-0.5 text-sm text-muted-foreground">{description}</p>
        )}
      </div>
      {action}
    </div>
  );
}

"use client";

import { Monitor, Moon, Sun } from "lucide-react";

import { cn } from "@/lib/utils";
import { useTheme, type ThemePreference } from "@/lib/theme";

const OPTIONS: { value: ThemePreference; label: string; icon: typeof Sun }[] = [
  { value: "light", label: "Light", icon: Sun },
  { value: "dark", label: "Dark", icon: Moon },
  { value: "system", label: "System", icon: Monitor },
];

/** Compact segmented control — sidebar footer. */
export function ThemeToggle({ className }: { className?: string }) {
  const { preference, setPreference, ready } = useTheme();

  return (
    <div
      role="radiogroup"
      aria-label="Color theme"
      data-testid="theme-toggle"
      className={cn(
        "flex items-center gap-0.5 rounded-lg border border-border/60 bg-surface-raised/60 p-0.5",
        className,
      )}
    >
      {OPTIONS.map(({ value, label, icon: Icon }) => {
        const active = ready && preference === value;
        return (
          <button
            key={value}
            type="button"
            role="radio"
            aria-checked={active}
            aria-label={`${label} theme`}
            title={`${label} theme`}
            data-testid={`theme-option-${value}`}
            onClick={() => setPreference(value)}
            className={cn(
              "flex h-7 flex-1 items-center justify-center rounded-md transition-all active:scale-[0.97]",
              "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/60",
              active
                ? "bg-accent/15 text-accent ring-1 ring-accent/25"
                : "text-muted hover:bg-surface-raised hover:text-foreground",
            )}
          >
            <Icon className="h-3.5 w-3.5" aria-hidden />
          </button>
        );
      })}
    </div>
  );
}

/** Labelled control with descriptions — Settings › Appearance. */
export function ThemePreferenceControl() {
  const { preference, resolved, setPreference, ready } = useTheme();

  return (
    <div
      role="radiogroup"
      aria-label="Color theme preference"
      data-testid="theme-preference-control"
      className="grid gap-2 sm:grid-cols-3"
    >
      {OPTIONS.map(({ value, label, icon: Icon }) => {
        const active = ready && preference === value;
        return (
          <button
            key={value}
            type="button"
            role="radio"
            aria-checked={active}
            data-testid={`theme-preference-${value}`}
            onClick={() => setPreference(value)}
            className={cn(
              "flex items-start gap-3 rounded-lg border px-3 py-3 text-left transition-all active:scale-[0.99]",
              "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/60",
              active
                ? "border-accent/40 bg-accent/10 ring-1 ring-accent/25"
                : "border-border/60 bg-surface-raised/40 hover:border-border hover:bg-surface-raised",
            )}
          >
            <Icon
              className={cn("mt-0.5 h-4 w-4 shrink-0", active ? "text-accent" : "text-muted")}
              aria-hidden
            />
            <span className="space-y-0.5">
              <span className="block text-sm font-medium text-foreground">{label}</span>
              <span className="block text-xs text-muted-foreground">
                {value === "system"
                  ? `Follows your device${ready ? ` — currently ${resolved}` : ""}`
                  : `Always ${label.toLowerCase()}`}
              </span>
            </span>
          </button>
        );
      })}
    </div>
  );
}

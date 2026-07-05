"use client";

import type { RunEvent } from "@/lib/types";
import { cn } from "@/lib/utils";

interface AgentStepFeedProps {
  events: RunEvent[];
  className?: string;
}

export function AgentStepFeed({ events, className }: AgentStepFeedProps) {
  const steps = events.filter((e) => e.type === "agent_step");

  return (
    <section className={cn("rounded-lg border border-border bg-surface", className)}>
      <div className="border-b border-border px-4 py-3">
        <h2 className="text-sm font-medium">Agent steps</h2>
        <p className="text-xs text-muted-foreground">Live analyst progress</p>
      </div>
      <ol className="max-h-96 space-y-0 overflow-y-auto">
        {steps.length === 0 ? (
          <li className="px-4 py-8 text-center text-sm text-muted-foreground">
            Waiting for first agent step…
          </li>
        ) : (
          steps.map((step, i) => (
            <li
              key={step.id ?? `${step.agent}-${step.step_order}-${i}`}
              className="flex gap-3 border-b border-border px-4 py-3 last:border-0"
            >
              <span className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-border text-xs tabular-nums">
                {step.step_order ?? i + 1}
              </span>
              <div className="min-w-0">
                <p className="text-sm font-medium capitalize">{step.agent?.replace(/_/g, " ")}</p>
                <p className="text-xs text-muted-foreground">{step.status ?? "completed"}</p>
              </div>
            </li>
          ))
        )}
      </ol>
    </section>
  );
}

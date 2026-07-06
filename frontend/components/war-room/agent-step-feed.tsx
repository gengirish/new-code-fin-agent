"use client";

import type { RunEvent } from "@/lib/types";
import { cn } from "@/lib/utils";

import { Panel } from "@/components/ui/panel";

interface AgentStepFeedProps {
  events: RunEvent[];
  className?: string;
}

export function AgentStepFeed({ events, className }: AgentStepFeedProps) {
  const steps = events.filter((e) => e.type === "agent_step");

  return (
    <Panel padding={false} className={cn("overflow-hidden", className)}>
      <div className="border-b border-border/60 px-5 py-4">
        <h2 className="font-display text-lg font-medium">Agent pipeline</h2>
        <p className="text-sm text-muted-foreground">Analyst progress in real time</p>
      </div>
      <ol className="max-h-[420px] overflow-y-auto">
        {steps.length === 0 ? (
          <li className="px-5 py-12 text-center text-sm text-muted-foreground">
            Waiting for first agent step…
          </li>
        ) : (
          steps.map((step, i) => (
            <li
              key={step.id ?? `${step.agent}-${step.step_order}-${i}`}
              data-testid="agent-step-item"
              className="flex gap-4 border-b border-border/40 px-5 py-4 last:border-0"
            >
              <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-accent/10 font-mono text-xs font-medium text-accent ring-1 ring-accent/20">
                {step.step_order ?? i + 1}
              </span>
              <div className="min-w-0 flex-1">
                <p className="text-sm font-medium capitalize text-foreground">
                  {step.agent?.replace(/_/g, " ")}
                </p>
                <p className="mt-0.5 text-xs uppercase tracking-wide text-muted-foreground">
                  {step.status ?? "completed"}
                </p>
              </div>
            </li>
          ))
        )}
      </ol>
    </Panel>
  );
}

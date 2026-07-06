"use client";

import {
  AlertCircle,
  CheckCircle2,
  CircleDashed,
  Loader2,
} from "lucide-react";

import type { RunEvent } from "@/lib/types";
import { cn, formatEventTime, parseStreamTimestamp } from "@/lib/utils";

import { Panel } from "@/components/ui/panel";

interface AgentStepFeedProps {
  events: RunEvent[];
  className?: string;
}

function eventTimestamp(step: RunEvent): Date | null {
  if (step.receivedAt) return new Date(step.receivedAt);
  return parseStreamTimestamp(step.id);
}

function StatusIcon({ status }: { status?: string }) {
  const normalized = status?.toLowerCase() ?? "completed";
  if (normalized === "failed" || normalized === "error") {
    return <AlertCircle className="h-4 w-4 text-destructive" />;
  }
  if (normalized === "running" || normalized === "pending") {
    return <Loader2 className="h-4 w-4 animate-spin text-accent" />;
  }
  if (normalized === "completed") {
    return <CheckCircle2 className="h-4 w-4 text-success" />;
  }
  return <CircleDashed className="h-4 w-4 text-muted-foreground" />;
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
          steps.map((step, i) => {
            const ts = eventTimestamp(step);
            return (
              <li
                key={step.id ?? `${step.agent}-${step.step_order}-${i}`}
                data-testid="agent-step-item"
                className="flex gap-4 border-b border-border/40 px-5 py-4 last:border-0"
              >
                <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-accent/10 font-mono text-xs font-medium text-accent ring-1 ring-accent/20">
                  {step.step_order ?? i + 1}
                </span>
                <div className="min-w-0 flex-1">
                  <div className="flex items-start justify-between gap-3">
                    <p className="text-sm font-medium capitalize text-foreground">
                      {step.agent?.replace(/_/g, " ")}
                    </p>
                    <time
                      dateTime={ts?.toISOString()}
                      className="shrink-0 font-mono text-[10px] tabular-nums text-muted"
                    >
                      {formatEventTime(ts)}
                    </time>
                  </div>
                  <div className="mt-1 flex items-center gap-1.5">
                    <StatusIcon status={step.status} />
                    <p className="text-xs uppercase tracking-wide text-muted-foreground">
                      {step.status ?? "completed"}
                    </p>
                  </div>
                </div>
              </li>
            );
          })
        )}
      </ol>
    </Panel>
  );
}

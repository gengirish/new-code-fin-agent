"use client";

import { useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  ChevronDown,
  CircleDashed,
  Loader2,
} from "lucide-react";

import type { RunEvent } from "@/lib/types";
import { sortStepsByOrder, stepTimeLabel } from "@/lib/step-time";
import { cn } from "@/lib/utils";

import { Panel } from "@/components/ui/panel";

interface AgentStepFeedProps {
  events: RunEvent[];
  className?: string;
}

function stepKey(step: RunEvent, index: number): string {
  return step.id ?? `${step.agent}-${step.step_order}-${index}`;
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
  // Execution order, each step at its own completed_at (QA D6).
  const steps = sortStepsByOrder(events.filter((e) => e.type === "agent_step"));
  const [expandedKey, setExpandedKey] = useState<string | null>(null);

  function toggleStep(key: string) {
    setExpandedKey((current) => (current === key ? null : key));
  }

  return (
    <Panel padding={false} className={cn("overflow-hidden", className)}>
      <div className="border-b border-border/60 px-5 py-4">
        <h2 className="font-display text-lg font-medium">Agent pipeline</h2>
        <p className="text-sm text-muted-foreground">
          Analyst progress in real time — click a step to view model thinking
        </p>
      </div>
      <ol className="max-h-[420px] overflow-y-auto">
        {steps.length === 0 ? (
          <li className="px-5 py-12 text-center text-sm text-muted-foreground">
            Waiting for first agent step…
          </li>
        ) : (
          steps.map((step, i) => {
            const key = stepKey(step, i);
            const time = stepTimeLabel(step);
            const isExpanded = expandedKey === key;
            const hasTranscript = Boolean(step.transcript?.trim());

            return (
              <li
                key={key}
                data-testid="agent-step-item"
                className="border-b border-border/40 last:border-0"
              >
                <button
                  type="button"
                  data-testid="agent-step-toggle"
                  aria-expanded={isExpanded}
                  onClick={() => toggleStep(key)}
                  className="flex w-full gap-4 px-5 py-4 text-left transition-colors hover:bg-muted/20 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40"
                >
                  <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-accent/10 font-mono text-xs font-medium text-accent ring-1 ring-accent/20">
                    {step.step_order ?? i + 1}
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-start justify-between gap-3">
                      <p className="text-sm font-medium capitalize text-foreground">
                        {step.agent?.replace(/_/g, " ")}
                      </p>
                      <div className="flex shrink-0 items-center gap-2">
                        <time
                          data-testid="agent-step-time"
                          dateTime={step.completed_at ?? undefined}
                          className="font-mono text-[10px] tabular-nums text-muted"
                        >
                          {time}
                        </time>
                        <ChevronDown
                          className={cn(
                            "h-4 w-4 text-muted-foreground transition-transform",
                            isExpanded && "rotate-180",
                          )}
                        />
                      </div>
                    </div>
                    <div className="mt-1 flex items-center gap-1.5">
                      <StatusIcon status={step.status} />
                      <p className="text-xs uppercase tracking-wide text-muted-foreground">
                        {step.status ?? "completed"}
                      </p>
                    </div>
                  </div>
                </button>
                {isExpanded && (
                  <div
                    data-testid="agent-step-transcript"
                    className="border-t border-border/30 bg-background/40 px-5 py-4"
                  >
                    {hasTranscript ? (
                      <p className="whitespace-pre-wrap text-sm leading-relaxed text-foreground/90">
                        {step.transcript}
                      </p>
                    ) : (
                      <p className="text-sm text-muted-foreground">
                        {step.status === "running" || step.status === "pending"
                          ? "Model thinking will appear when this step completes…"
                          : "No thinking captured for this step."}
                      </p>
                    )}
                  </div>
                )}
              </li>
            );
          })
        )}
      </ol>
    </Panel>
  );
}

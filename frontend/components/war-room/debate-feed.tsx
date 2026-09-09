"use client";

import { Loader2 } from "lucide-react";

import type { RunEvent } from "@/lib/types";
import { cn } from "@/lib/utils";

import { Panel } from "@/components/ui/panel";

interface DebateFeedProps {
  events: RunEvent[];
  runStatus?: string;
  className?: string;
}

// The graph runs these before the first researcher speaks (quorum/agents/graph.py).
// The debate floor is legitimately empty until they finish, which is most of a run —
// so it says which stage it is waiting on rather than sitting on one static line.
const PRE_DEBATE_STAGES = [
  "fundamentals_analyst",
  "sentiment_analyst",
  "news_analyst",
  "technical_analyst",
  "credibility_scorer",
] as const;

const STAGE_LABEL: Record<string, string> = {
  fundamentals_analyst: "Fundamentals analyst",
  sentiment_analyst: "Sentiment analyst",
  news_analyst: "News analyst",
  technical_analyst: "Technical analyst",
  credibility_scorer: "Credibility scorer",
};

function isRunning(status?: string): boolean {
  const s = status?.toLowerCase();
  return s === "running" || s === "pending";
}

const DEBATE_AGENTS = new Set([
  "bull_researcher",
  "bear_researcher",
  "aggressive_debator",
  "conservative_debator",
  "neutral_debator",
  "risk",
  "risk_aggressive",
  "risk_conservative",
  "risk_neutral",
]);

function agentTone(agent?: string): string {
  if (!agent) return "text-muted-foreground";
  if (agent.includes("bull")) return "text-bull";
  if (agent.includes("bear")) return "text-bear";
  return "text-accent";
}

export function DebateFeed({ events, runStatus, className }: DebateFeedProps) {
  const debateSteps = events.filter(
    (e) =>
      e.type === "debate" ||
      (e.type === "agent_step" && e.agent && DEBATE_AGENTS.has(e.agent)),
  );

  const agentSteps = events.filter((e) => e.type === "agent_step" && e.agent);
  const isTerminal = runStatus === "completed" || runStatus === "failed";

  // How far through the pre-debate stages are we? Counted from the steps that have
  // actually arrived, so it stays honest if the stream drops an event.
  const stagesSeen = PRE_DEBATE_STAGES.filter((stage) =>
    agentSteps.some((e) => e.agent === stage && !isRunning(e.status)),
  );
  const activeStep = agentSteps.find((e) => isRunning(e.status));
  const activeLabel = activeStep?.agent
    ? (STAGE_LABEL[activeStep.agent] ?? activeStep.agent.replace(/_/g, " "))
    : null;

  return (
    <Panel padding={false} className={cn("overflow-hidden", className)} data-testid="debate-feed">
      <div className="border-b border-border/60 px-5 py-4">
        <h2 className="font-display text-lg font-medium">Debate floor</h2>
        <p className="text-sm text-muted-foreground">Bull, bear, and risk committee</p>
      </div>
      <ul className="max-h-80 space-y-3 overflow-y-auto p-5">
        {debateSteps.length === 0 ? (
          <li className="py-8 text-center text-sm text-muted-foreground" data-testid="debate-feed-empty">
            {isTerminal ? (
              "No debate rounds were recorded for this run."
            ) : (
              <span className="flex flex-col items-center gap-3">
                <span className="flex items-center gap-2 text-foreground">
                  <Loader2 className="h-4 w-4 animate-spin text-accent" aria-hidden />
                  {activeLabel ? `${activeLabel} working…` : "Analysis in progress…"}
                </span>
                <span className="w-48">
                  <span
                    className="flex h-1 w-full overflow-hidden rounded-full bg-border/60"
                    role="progressbar"
                    aria-valuemin={0}
                    aria-valuemax={PRE_DEBATE_STAGES.length}
                    aria-valuenow={stagesSeen.length}
                    aria-label="Stages completed before the debate opens"
                  >
                    <span
                      className="h-full rounded-full bg-accent transition-[width] duration-500"
                      style={{
                        width: `${(stagesSeen.length / PRE_DEBATE_STAGES.length) * 100}%`,
                      }}
                    />
                  </span>
                </span>
                <span className="text-xs">
                  {stagesSeen.length} of {PRE_DEBATE_STAGES.length} stages complete — bull and
                  bear open once the credibility scorer finishes
                </span>
              </span>
            )}
          </li>
        ) : (
          debateSteps.map((item, i) => (
            <li
              key={item.id ?? `debate-${i}`}
              data-testid="debate-feed-item"
              className="rounded-lg border border-border/50 bg-background/60 px-4 py-3"
            >
              <p
                className={cn(
                  "text-[11px] font-medium uppercase tracking-[0.12em]",
                  agentTone(item.agent),
                )}
              >
                {item.agent?.replace(/_/g, " ") ?? `Round ${item.round ?? i + 1}`}
              </p>
              <p className="mt-2 text-sm leading-relaxed text-foreground">
                {item.transcript ??
                  `${item.agent?.replace(/_/g, " ")} completed — claims loading…`}
              </p>
            </li>
          ))
        )}
      </ul>
    </Panel>
  );
}

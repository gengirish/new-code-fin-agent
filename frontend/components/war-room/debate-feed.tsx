"use client";

import type { RunEvent } from "@/lib/types";
import { cn } from "@/lib/utils";

import { Panel } from "@/components/ui/panel";

interface DebateFeedProps {
  events: RunEvent[];
  className?: string;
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

export function DebateFeed({ events, className }: DebateFeedProps) {
  const debateSteps = events.filter(
    (e) =>
      e.type === "debate" ||
      (e.type === "agent_step" && e.agent && DEBATE_AGENTS.has(e.agent)),
  );

  return (
    <Panel padding={false} className={cn("overflow-hidden", className)} data-testid="debate-feed">
      <div className="border-b border-border/60 px-5 py-4">
        <h2 className="font-display text-lg font-medium">Debate floor</h2>
        <p className="text-sm text-muted-foreground">Bull, bear, and risk committee</p>
      </div>
      <ul className="max-h-80 space-y-3 overflow-y-auto p-5">
        {debateSteps.length === 0 ? (
          <li className="py-8 text-center text-sm text-muted-foreground">
            Debate rounds stream here once researchers engage.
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

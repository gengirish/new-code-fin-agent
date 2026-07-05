"use client";

import type { RunEvent } from "@/lib/types";
import { cn } from "@/lib/utils";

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
]);

export function DebateFeed({ events, className }: DebateFeedProps) {
  const debateSteps = events.filter(
    (e) =>
      e.type === "debate" ||
      (e.type === "agent_step" && e.agent && DEBATE_AGENTS.has(e.agent)),
  );

  return (
    <section className={cn("rounded-lg border border-border bg-surface", className)}>
      <div className="border-b border-border px-4 py-3">
        <h2 className="text-sm font-medium">Debate</h2>
        <p className="text-xs text-muted-foreground">Bull / bear and risk committee</p>
      </div>
      <ul className="max-h-64 space-y-3 overflow-y-auto p-4">
        {debateSteps.length === 0 ? (
          <li className="text-center text-sm text-muted-foreground">
            Debate rounds stream here once researchers engage.
          </li>
        ) : (
          debateSteps.map((item, i) => (
            <li
              key={item.id ?? `debate-${i}`}
              className="rounded-md border border-border bg-background px-3 py-2"
            >
              <p className="text-xs font-medium uppercase tracking-wide text-accent">
                {item.agent?.replace(/_/g, " ") ?? `Round ${item.round ?? i + 1}`}
              </p>
              <p className="mt-1 text-sm text-foreground">
                {item.transcript ??
                  `${item.agent?.replace(/_/g, " ")} completed — claims loading…`}
              </p>
            </li>
          ))
        )}
      </ul>
    </section>
  );
}

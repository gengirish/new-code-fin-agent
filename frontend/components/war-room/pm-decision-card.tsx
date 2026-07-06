"use client";

import { Gavel, Scale, Sparkles } from "lucide-react";

import { Panel } from "@/components/ui/panel";
import type { AnalysisRun, Claim, Decision, PmDecision, RunEvent } from "@/lib/types";
import { cn } from "@/lib/utils";

interface PmDecisionCardProps {
  run: AnalysisRun | undefined;
  claims: Claim[];
  events: RunEvent[];
  journalDecision?: Decision | null;
  className?: string;
}

const PM_AGENTS = new Set(["portfolio_manager", "pm"]);

function ratingStyles(rating: string): string {
  const normalized = rating.toLowerCase();
  if (normalized === "buy" || normalized === "overweight") {
    return "bg-bull/15 text-bull ring-bull/30";
  }
  if (normalized === "sell" || normalized === "underweight") {
    return "bg-bear/15 text-bear ring-bear/30";
  }
  return "bg-accent/15 text-accent ring-accent/30";
}

function derivePmDecision(
  run: AnalysisRun | undefined,
  claims: Claim[],
  events: RunEvent[],
  journalDecision?: Decision | null,
): PmDecision | null {
  const completeEvent = events.find((e) => e.type === "run_complete");
  const conviction =
    completeEvent?.conviction ?? journalDecision?.conviction ?? run?.conviction ?? null;

  if (journalDecision) {
    return {
      rating: journalDecision.action,
      thesis: journalDecision.thesis_summary,
      dissent: journalDecision.dissent_summary,
      conviction,
    };
  }

  const pmClaims = claims.filter((c) => PM_AGENTS.has(c.agent.toLowerCase()));
  const traderClaims = claims.filter((c) => c.agent.toLowerCase() === "trader");
  const primary = pmClaims[0] ?? traderClaims[0];

  if (!primary && conviction == null && run?.status !== "completed") {
    return null;
  }

  return {
    rating: primary?.stance ?? "hold",
    thesis: primary?.text ?? "Thesis will appear when the portfolio manager completes synthesis.",
    dissent:
      pmClaims.length > 1
        ? pmClaims.slice(1).map((c) => c.text).join(" ")
        : "Dissent summary will appear after debate synthesis.",
    conviction,
  };
}

export function PmDecisionCard({
  run,
  claims,
  events,
  journalDecision,
  className,
}: PmDecisionCardProps) {
  const decision = derivePmDecision(run, claims, events, journalDecision);
  const isComplete = run?.status === "completed";

  if (!decision && !isComplete) {
    return null;
  }

  if (!decision) {
    return (
      <Panel className={cn("border-dashed", className)} data-testid="pm-decision-card">
        <p className="text-sm text-muted-foreground">Awaiting portfolio manager decision…</p>
      </Panel>
    );
  }

  const pct =
    decision.conviction != null
      ? Math.round(Math.min(1, Math.max(0, decision.conviction)) * 100)
      : null;

  return (
    <Panel className={className} data-testid="pm-decision-card">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-accent/10 ring-1 ring-accent/25">
            <Gavel className="h-5 w-5 text-accent" />
          </div>
          <div>
            <p className="text-[11px] font-medium uppercase tracking-[0.14em] text-muted-foreground">
              Portfolio manager decision
            </p>
            <div className="mt-1 flex flex-wrap items-center gap-2">
              <span
                className={cn(
                  "inline-flex rounded-full px-2.5 py-0.5 text-xs font-semibold uppercase tracking-wide ring-1",
                  ratingStyles(decision.rating),
                )}
              >
                {decision.rating}
              </span>
              {pct != null && (
                <span className="font-mono text-sm tabular-nums text-foreground">
                  {pct}% conviction
                </span>
              )}
            </div>
          </div>
        </div>
        {isComplete && (
          <span className="inline-flex items-center gap-1.5 text-xs text-muted-foreground">
            <Sparkles className="h-3.5 w-3.5 text-accent" />
            Final
          </span>
        )}
      </div>

      <div className="mt-5 space-y-4">
        <div>
          <h3 className="text-[11px] font-medium uppercase tracking-[0.12em] text-muted-foreground">
            Investment thesis
          </h3>
          <p className="mt-2 text-sm leading-relaxed text-foreground">{decision.thesis}</p>
        </div>

        {decision.dissent && (
          <div className="rounded-lg border border-border/50 bg-background/40 p-4">
            <div className="flex items-center gap-2">
              <Scale className="h-4 w-4 text-muted-foreground" />
              <h3 className="text-[11px] font-medium uppercase tracking-[0.12em] text-muted-foreground">
                Recorded dissent
              </h3>
            </div>
            <p className="mt-2 text-sm leading-relaxed text-muted-foreground">
              {decision.dissent}
            </p>
          </div>
        )}
      </div>
    </Panel>
  );
}

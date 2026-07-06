"use client";

import { useQuery } from "@tanstack/react-query";
import { BarChart3, TrendingUp } from "lucide-react";

import { PageHeader } from "@/components/ui/page-header";
import { Panel } from "@/components/ui/panel";
import { StatCard } from "@/components/ui/stat-card";
import { getJournalCalibration, getJournalDecisions } from "@/lib/api";
import type { Decision } from "@/lib/types";
import { cn } from "@/lib/utils";

function OutcomeBadge({ decision }: { decision: Decision }) {
  const outcome = decision.outcome;
  if (!outcome) {
    return (
      <span className="inline-flex rounded-full bg-surface-raised px-2.5 py-0.5 text-[11px] font-medium uppercase tracking-wide text-muted-foreground ring-1 ring-border/60">
        Pending
      </span>
    );
  }
  return (
    <span
      className={cn(
        "inline-flex rounded-full px-2.5 py-0.5 text-[11px] font-medium uppercase tracking-wide ring-1",
        outcome.was_correct
          ? "bg-success/10 text-success ring-success/25"
          : "bg-destructive/10 text-destructive ring-destructive/25",
      )}
    >
      {outcome.was_correct ? "Correct" : "Miss"}
    </span>
  );
}

export default function JournalPage() {
  const decisionsQuery = useQuery({
    queryKey: ["journal-decisions"],
    queryFn: getJournalDecisions,
  });

  const calibrationQuery = useQuery({
    queryKey: ["journal-calibration"],
    queryFn: getJournalCalibration,
  });

  const decisions = decisionsQuery.data ?? [];
  const calibration = calibrationQuery.data;

  return (
    <div>
      <PageHeader
        eyebrow="Decision memory"
        title="Journal"
        description="Every thesis, its measured outcome, and your firm's rolling calibration — the flywheel proof."
      />

      <div className="mb-8 grid gap-4 sm:grid-cols-3 animate-in animate-in-delay-1">
        <StatCard
          label="Hit rate"
          value={calibration ? `${Math.round(calibration.hit_rate * 100)}%` : "—"}
          hint="All measured decisions"
        />
        <StatCard
          label="Rolling 30d"
          value={calibration ? `${Math.round(calibration.rolling_30d * 100)}%` : "—"}
          hint="Recent calibration"
        />
        <StatCard
          label="By horizon"
          value={
            calibration && Object.keys(calibration.by_horizon).length > 0
              ? Object.entries(calibration.by_horizon)
                  .map(([h, r]) => `${h} ${Math.round(r * 100)}%`)
                  .join(" · ")
              : "—"
          }
          icon={<TrendingUp className="h-4 w-4 text-accent" />}
        />
      </div>

      <Panel padding={false} className="animate-in animate-in-delay-2 overflow-hidden">
        <div className="flex items-center justify-between border-b border-border/60 px-5 py-4">
          <div>
            <h2 className="font-display text-lg font-medium">Decision log</h2>
            <p className="text-sm text-muted-foreground">
              {decisions.length} recorded {decisions.length === 1 ? "thesis" : "theses"}
            </p>
          </div>
          <BarChart3 className="h-5 w-5 text-muted" />
        </div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[640px] text-left text-sm">
            <thead className="bg-surface-raised/50 text-[11px] uppercase tracking-[0.12em] text-muted-foreground">
              <tr>
                <th className="px-5 py-3 font-medium">Ticker</th>
                <th className="px-5 py-3 font-medium">Action</th>
                <th className="px-5 py-3 font-medium">Conviction</th>
                <th className="px-5 py-3 font-medium">Decided</th>
                <th className="px-5 py-3 font-medium">Outcome</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/40">
              {decisionsQuery.isLoading ? (
                <tr>
                  <td colSpan={5} className="px-5 py-12 text-center text-muted-foreground">
                    Loading decisions…
                  </td>
                </tr>
              ) : decisions.length === 0 ? (
                <tr>
                  <td colSpan={5} className="px-5 py-12 text-center">
                    <p className="text-muted-foreground">No decisions recorded yet.</p>
                    <p className="mt-1 text-xs text-muted">
                      Complete a War Room run to create your first journal entry.
                    </p>
                  </td>
                </tr>
              ) : (
                decisions.map((d) => (
                  <tr key={d.id} className="transition-colors hover:bg-surface-raised/40">
                    <td className="px-5 py-4 font-mono font-medium text-foreground">{d.ticker}</td>
                    <td className="px-5 py-4 capitalize text-muted-foreground">{d.action}</td>
                    <td className="px-5 py-4 font-mono tabular-nums">
                      {Math.round(d.conviction * 100)}%
                    </td>
                    <td className="px-5 py-4 text-muted-foreground">
                      {new Date(d.decided_at).toLocaleDateString()}
                    </td>
                    <td className="px-5 py-4">
                      <OutcomeBadge decision={d} />
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </Panel>
    </div>
  );
}

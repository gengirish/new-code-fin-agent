"use client";

import { useQuery } from "@tanstack/react-query";
import { TrendingUp } from "lucide-react";

import { getJournalCalibration, getJournalDecisions } from "@/lib/api";
import type { Decision } from "@/lib/types";
import { cn } from "@/lib/utils";

function OutcomeBadge({ decision }: { decision: Decision }) {
  const outcome = decision.outcome;
  if (!outcome) {
    return (
      <span className="rounded-full bg-border px-2 py-0.5 text-xs text-muted-foreground">
        Pending
      </span>
    );
  }
  return (
    <span
      className={cn(
        "rounded-full px-2 py-0.5 text-xs font-medium",
        outcome.was_correct
          ? "bg-success/15 text-success"
          : "bg-destructive/15 text-destructive",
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
  const journalUnavailable =
    decisionsQuery.isSuccess && decisions.length === 0 && calibration === null;

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-2xl font-semibold">Decision Journal</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Past theses, measured outcomes, and calibration — your flywheel proof.
        </p>
      </div>

      {journalUnavailable && (
        <div className="rounded-lg border border-border bg-surface px-4 py-3 text-sm text-muted-foreground">
          Journal API not available yet (Phase 4). Decisions and calibration will populate here
          once the flywheel ships.
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-3">
        <div className="rounded-lg border border-border bg-surface p-4">
          <p className="text-xs uppercase tracking-wide text-muted-foreground">Hit rate</p>
          <p className="mt-1 text-3xl font-semibold tabular-nums">
            {calibration ? `${Math.round(calibration.hit_rate * 100)}%` : "—"}
          </p>
        </div>
        <div className="rounded-lg border border-border bg-surface p-4">
          <p className="text-xs uppercase tracking-wide text-muted-foreground">Rolling 30d</p>
          <p className="mt-1 text-3xl font-semibold tabular-nums">
            {calibration ? `${Math.round(calibration.rolling_30d * 100)}%` : "—"}
          </p>
        </div>
        <div className="rounded-lg border border-border bg-surface p-4">
          <div className="flex items-center gap-2 text-xs uppercase tracking-wide text-muted-foreground">
            <TrendingUp className="h-3.5 w-3.5" />
            By horizon
          </div>
          <ul className="mt-2 space-y-1 text-sm">
            {calibration && Object.keys(calibration.by_horizon).length > 0 ? (
              Object.entries(calibration.by_horizon).map(([horizon, rate]) => (
                <li key={horizon} className="flex justify-between tabular-nums">
                  <span className="text-muted-foreground">{horizon}</span>
                  <span>{Math.round(rate * 100)}%</span>
                </li>
              ))
            ) : (
              <li className="text-muted-foreground">—</li>
            )}
          </ul>
        </div>
      </div>

      <div className="overflow-hidden rounded-lg border border-border bg-surface">
        <table className="w-full text-left text-sm">
          <thead className="border-b border-border bg-background/50 text-xs uppercase tracking-wide text-muted-foreground">
            <tr>
              <th className="px-4 py-3 font-medium">Ticker</th>
              <th className="px-4 py-3 font-medium">Action</th>
              <th className="px-4 py-3 font-medium">Conviction</th>
              <th className="px-4 py-3 font-medium">Decided</th>
              <th className="px-4 py-3 font-medium">Outcome</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {decisionsQuery.isLoading ? (
              <tr>
                <td colSpan={5} className="px-4 py-8 text-center text-muted-foreground">
                  Loading…
                </td>
              </tr>
            ) : decisions.length === 0 ? (
              <tr>
                <td colSpan={5} className="px-4 py-8 text-center text-muted-foreground">
                  No decisions recorded yet.
                </td>
              </tr>
            ) : (
              decisions.map((d) => (
                <tr key={d.id} className="hover:bg-border/30">
                  <td className="px-4 py-3 font-medium">{d.ticker}</td>
                  <td className="px-4 py-3 capitalize">{d.action}</td>
                  <td className="px-4 py-3 tabular-nums">{Math.round(d.conviction * 100)}%</td>
                  <td className="px-4 py-3 text-muted-foreground">
                    {new Date(d.decided_at).toLocaleDateString()}
                  </td>
                  <td className="px-4 py-3">
                    <OutcomeBadge decision={d} />
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      <p className="text-xs text-muted-foreground">
        Not investment advice. Research tooling only.
      </p>
    </div>
  );
}

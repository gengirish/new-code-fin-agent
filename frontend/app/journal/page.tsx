"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { BarChart3, ChevronDown, ChevronRight, TrendingUp } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { trackJournalViewed } from "@/lib/analytics";

import { PageHeader } from "@/components/ui/page-header";
import { Panel } from "@/components/ui/panel";
import { StatCard } from "@/components/ui/stat-card";
import { getJournalCalibration, getJournalDecisions } from "@/lib/api";
import type { Calibration, Decision } from "@/lib/types";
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

function CalibrationChart({ calibration }: { calibration: Calibration | null | undefined }) {
  const horizons = calibration ? Object.entries(calibration.by_horizon) : [];
  const maxRate = Math.max(...horizons.map(([, r]) => r), 0.01);

  if (horizons.length === 0) {
    return (
      <Panel className="animate-in animate-in-delay-1" data-testid="journal-calibration">
        <p className="text-sm text-muted-foreground">No horizon calibration data yet.</p>
      </Panel>
    );
  }

  return (
    <Panel className="animate-in animate-in-delay-1" data-testid="journal-calibration">
      <div className="mb-4 flex items-center justify-between">
        <div>
          <h2 className="font-display text-lg font-medium">Calibration by horizon</h2>
          <p className="text-sm text-muted-foreground">Hit rate at each measurement window</p>
        </div>
        <BarChart3 className="h-5 w-5 text-muted" />
      </div>
      <div className="space-y-4">
        {horizons.map(([horizon, rate]) => {
          const pct = Math.round(rate * 100);
          const widthPct = (rate / maxRate) * 100;
          return (
            <div key={horizon}>
              <div className="mb-1.5 flex items-baseline justify-between text-sm">
                <span className="font-medium capitalize text-foreground">{horizon}</span>
                <span className="font-mono tabular-nums text-muted-foreground">{pct}%</span>
              </div>
              <div className="relative h-3 overflow-hidden rounded-full bg-border/50">
                <div
                  className="absolute inset-y-0 left-0 rounded-full bg-gradient-to-r from-accent/70 to-accent transition-all duration-500"
                  style={{ width: `${widthPct}%` }}
                />
              </div>
            </div>
          );
        })}
      </div>
    </Panel>
  );
}

function DecisionRow({ decision }: { decision: Decision }) {
  const [expanded, setExpanded] = useState(false);

  return (
    <>
      <tr
        className="cursor-pointer transition-colors hover:bg-surface-raised/40"
        onClick={() => setExpanded((v) => !v)}
      >
        <td className="px-5 py-4">
          <span className="inline-flex items-center gap-2">
            {expanded ? (
              <ChevronDown className="h-4 w-4 text-muted-foreground" />
            ) : (
              <ChevronRight className="h-4 w-4 text-muted-foreground" />
            )}
            <span className="font-mono font-medium text-foreground">{decision.ticker}</span>
            <Link
              href={`/journal/${decision.id}`}
              data-testid="journal-detail-link"
              onClick={(e) => e.stopPropagation()}
              className="text-xs text-accent hover:underline"
            >
              Detail
            </Link>
          </span>
        </td>
        <td className="px-5 py-4 capitalize text-muted-foreground">{decision.action}</td>
        <td className="px-5 py-4 font-mono tabular-nums">
          {Math.round(decision.conviction * 100)}%
        </td>
        <td className="px-5 py-4 text-muted-foreground">
          {new Date(decision.decided_at).toLocaleDateString()}
        </td>
        <td className="px-5 py-4">
          <OutcomeBadge decision={decision} />
        </td>
      </tr>
      {expanded && (
        <tr className="bg-surface-raised/30">
          <td colSpan={5} className="px-5 py-4">
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <h3 className="text-[11px] font-medium uppercase tracking-[0.12em] text-muted-foreground">
                  Thesis summary
                </h3>
                <p className="mt-2 text-sm leading-relaxed text-foreground">
                  {decision.thesis_summary || "No thesis recorded."}
                </p>
              </div>
              <div>
                <h3 className="text-[11px] font-medium uppercase tracking-[0.12em] text-muted-foreground">
                  Dissent summary
                </h3>
                <p className="mt-2 text-sm leading-relaxed text-muted-foreground">
                  {decision.dissent_summary || "No dissent recorded."}
                </p>
              </div>
            </div>
            {decision.lesson && (
              <div className="mt-4 rounded-lg border border-border/50 bg-background/40 p-4">
                <h3 className="text-[11px] font-medium uppercase tracking-[0.12em] text-accent">
                  Lesson learned
                </h3>
                <p className="mt-2 text-sm leading-relaxed text-foreground">{decision.lesson.text}</p>
              </div>
            )}
          </td>
        </tr>
      )}
    </>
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
  const journalTracked = useRef(false);

  useEffect(() => {
    if (journalTracked.current || decisionsQuery.isLoading) return;
    journalTracked.current = true;
    trackJournalViewed({
      hit_rate: calibration?.hit_rate ?? null,
      rolling_30d: calibration?.rolling_30d ?? null,
      total_outcomes: calibration?.total_outcomes ?? null,
      decision_count: decisions.length,
    });
  }, [decisionsQuery.isLoading, calibration, decisions.length]);

  return (
    <div>
      <PageHeader
        eyebrow="Decision memory"
        title="Journal"
        description="Every thesis, its measured outcome, and your firm's rolling calibration — the flywheel proof."
      />

      <div className="mb-8 grid gap-4 sm:grid-cols-3 animate-in animate-in-delay-1" data-testid="journal-stats">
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
          label="Outcomes"
          value={
            calibration?.total_outcomes != null
              ? `${calibration.correct_outcomes ?? 0}/${calibration.total_outcomes}`
              : "—"
          }
          icon={<TrendingUp className="h-4 w-4 text-accent" />}
        />
      </div>

      <div className="mb-8">
        <CalibrationChart calibration={calibration} />
      </div>

      <Panel padding={false} className="animate-in animate-in-delay-2 overflow-hidden" data-testid="journal-decision-log">
        <div className="flex items-center justify-between border-b border-border/60 px-5 py-4">
          <div>
            <h2 className="font-display text-lg font-medium">Decision log</h2>
            <p className="text-sm text-muted-foreground">
              {decisions.length} recorded {decisions.length === 1 ? "thesis" : "theses"} · click a row
              for detail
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
                decisions.map((d) => <DecisionRow key={d.id} decision={d} />)
              )}
            </tbody>
          </table>
        </div>
      </Panel>
    </div>
  );
}

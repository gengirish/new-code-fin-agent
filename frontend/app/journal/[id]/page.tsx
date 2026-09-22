"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, ExternalLink, Loader2 } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";

import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/ui/page-header";
import { Panel } from "@/components/ui/panel";
import { ApiRequestError, getDecisionDetail } from "@/lib/api";
import type { DecisionOutcome } from "@/lib/types";
import { cn } from "@/lib/utils";

function OutcomeCell({ value, positive }: { value: string; positive?: boolean }) {
  return (
    <span
      className={cn(
        "font-mono tabular-nums",
        positive === true && "text-success",
        positive === false && "text-destructive",
      )}
    >
      {value}
    </span>
  );
}

function OutcomesTable({ outcomes }: { outcomes: DecisionOutcome[] }) {
  if (outcomes.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">No outcomes measured yet.</p>
    );
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[520px] text-left text-sm">
        <thead className="text-[11px] uppercase tracking-[0.12em] text-muted-foreground">
          <tr>
            <th className="pb-3 pr-4 font-medium">Horizon</th>
            <th className="pb-3 pr-4 font-medium">Return</th>
            <th className="pb-3 pr-4 font-medium">Benchmark</th>
            <th className="pb-3 pr-4 font-medium">Result</th>
            <th className="pb-3 font-medium">Measured</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-border/40">
          {outcomes.map((o) => (
            <tr key={o.id}>
              <td className="py-3 pr-4 capitalize text-foreground">{o.horizon}</td>
              <td className="py-3 pr-4">
                <OutcomeCell
                  value={`${(o.realized_return * 100).toFixed(1)}%`}
                  positive={o.realized_return >= 0}
                />
              </td>
              <td className="py-3 pr-4">
                <OutcomeCell value={`${(o.benchmark_return * 100).toFixed(1)}%`} />
              </td>
              <td className="py-3 pr-4">
                <span
                  className={cn(
                    "inline-flex rounded-full px-2.5 py-0.5 text-[11px] font-medium uppercase tracking-wide ring-1",
                    o.was_correct
                      ? "bg-success/10 text-success ring-success/25"
                      : "bg-destructive/10 text-destructive ring-destructive/25",
                  )}
                >
                  {o.was_correct ? "Correct" : "Miss"}
                </span>
                {o.returns_source === "stub" && (
                  <span
                    data-testid="outcome-stub-badge"
                    title="No price series for this window: returns are synthetic, not measured."
                    className="ml-2 inline-flex rounded-full bg-warning/10 px-2.5 py-0.5 text-[11px] font-medium uppercase tracking-wide text-warning ring-1 ring-warning/25"
                  >
                    Stub returns
                  </span>
                )}
              </td>
              <td className="py-3 text-muted-foreground">
                {new Date(o.measured_at).toLocaleDateString()}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function DecisionDetailPage() {
  const params = useParams<{ id: string }>();
  const decisionId = params.id;

  const { data, isLoading, error } = useQuery({
    queryKey: ["journal-decision", decisionId],
    queryFn: () => getDecisionDetail(decisionId),
    enabled: Boolean(decisionId),
  });

  if (isLoading) {
    return (
      <div className="flex min-h-[40vh] items-center justify-center text-muted-foreground">
        <Loader2 className="mr-2 h-5 w-5 animate-spin" />
        Loading decision…
      </div>
    );
  }

  if (error instanceof ApiRequestError && error.status === 404) {
    return (
      <div>
        <Link
          href="/journal"
          className="mb-6 inline-flex items-center gap-2 text-sm text-muted-foreground hover:text-foreground"
        >
          <ArrowLeft className="h-4 w-4" />
          Back to journal
        </Link>
        <Panel>
          <p className="text-sm text-muted-foreground">Decision not found.</p>
        </Panel>
      </div>
    );
  }

  if (error || !data) {
    return (
      <div>
        <Link
          href="/journal"
          className="mb-6 inline-flex items-center gap-2 text-sm text-muted-foreground hover:text-foreground"
        >
          <ArrowLeft className="h-4 w-4" />
          Back to journal
        </Link>
        <Panel>
          <p className="text-sm text-destructive">Could not load decision detail.</p>
        </Panel>
      </div>
    );
  }

  const { decision, outcomes, lesson } = data;

  return (
    <div data-testid="decision-detail">
      <Link
        href="/journal"
        className="mb-4 inline-flex items-center gap-2 text-sm text-muted-foreground transition-colors hover:text-foreground"
      >
        <ArrowLeft className="h-4 w-4" />
        Back to journal
      </Link>

      <PageHeader
        eyebrow="Decision detail"
        title={decision.ticker}
        description={`${decision.action} · ${Math.round(decision.conviction * 100)}% conviction · decided ${new Date(decision.decided_at).toLocaleDateString()}`}
        action={
          <Link href={`/war-room/${decision.analysis_run_id}`}>
            <Button variant="secondary">
              <ExternalLink className="h-4 w-4" />
              View War Room run
            </Button>
          </Link>
        }
      />

      <div className="space-y-4 animate-in animate-in-delay-1">
        <div className="grid gap-4 md:grid-cols-2">
          <Panel>
            <h2 className="text-[11px] font-medium uppercase tracking-[0.12em] text-muted-foreground">
              Thesis
            </h2>
            <p className="mt-3 text-sm leading-relaxed text-foreground">
              {decision.thesis_summary || "No thesis recorded."}
            </p>
          </Panel>
          <Panel>
            <h2 className="text-[11px] font-medium uppercase tracking-[0.12em] text-muted-foreground">
              Dissent
            </h2>
            <p className="mt-3 text-sm leading-relaxed text-muted-foreground">
              {decision.dissent_summary || "No dissent recorded."}
            </p>
          </Panel>
        </div>

        <Panel>
          <h2 className="font-display text-lg font-medium">Outcomes</h2>
          <p className="mt-1 text-sm text-muted-foreground">
            Measured performance at each horizon window
          </p>
          <div className="mt-4">
            <OutcomesTable outcomes={outcomes} />
          </div>
        </Panel>

        {lesson && (
          <Panel className="border-accent/20 bg-accent/5">
            <h2 className="text-[11px] font-medium uppercase tracking-[0.12em] text-accent">
              Lesson learned
            </h2>
            <p className="mt-3 text-sm leading-relaxed text-foreground">{lesson.text}</p>
            <p className="mt-3 text-xs text-muted-foreground">
              Recorded {new Date(lesson.created_at).toLocaleDateString()}
            </p>
          </Panel>
        )}
      </div>
    </div>
  );
}

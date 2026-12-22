"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, ExternalLink, Loader2 } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";

import { ApprovalBadge } from "@/components/approval-badge";
import { ButtonLink } from "@/components/ui/button";
import { PageHeader } from "@/components/ui/page-header";
import { Panel } from "@/components/ui/panel";
import { ApiRequestError, getDecisionDetail } from "@/lib/api";
import { OutcomeResultBadge } from "@/components/outcome-result-badge";
import { formatReturn } from "@/lib/outcomes";
import { thesisSections } from "@/lib/thesis";
import type { DecisionOutcome } from "@/lib/types";
import { cn, formatDateIST } from "@/lib/utils";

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
                  value={formatReturn(o.realized_return)}
                  positive={o.realized_return == null ? undefined : o.realized_return >= 0}
                />
              </td>
              <td className="py-3 pr-4" data-testid="outcome-benchmark">
                <OutcomeCell value={formatReturn(o.benchmark_return)} />
                {o.benchmark_symbol && (
                  <span className="ml-1.5 text-xs text-muted-foreground">{o.benchmark_symbol}</span>
                )}
              </td>
              <td className="py-3 pr-4">
                <OutcomeResultBadge result={o.result} reason={o.unscored_reason} />
              </td>
              <td className="py-3 text-muted-foreground">{formatDateIST(o.measured_at)}</td>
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
  const thesis = thesisSections(decision.thesis_summary, data.bull_case, data.bear_case);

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
        description={`${decision.action} · ${Math.round(decision.conviction * 100)}% conviction · decided ${formatDateIST(decision.decided_at)}`}
        action={
          <div className="flex items-center gap-3">
            <ApprovalBadge source={decision.finalization_source} />
            <ButtonLink
              href={`/war-room/${decision.analysis_run_id}`}
              variant="secondary"
              data-testid="view-war-room-run"
            >
              <ExternalLink className="h-4 w-4" />
              View War Room run
            </ButtonLink>
          </div>
        }
      />

      <div className="space-y-4 animate-in animate-in-delay-1">
        <div className="grid gap-4 md:grid-cols-2">
          <Panel>
            <h2 className="text-[11px] font-medium uppercase tracking-[0.12em] text-muted-foreground">
              Thesis
            </h2>
            {thesis.summary && (
              <p className="mt-3 text-sm leading-relaxed text-foreground">{thesis.summary}</p>
            )}
            {thesis.bull && (
              <div className="mt-3" data-testid="thesis-bull-case">
                <h3 className="text-xs font-medium text-bull">Bull case</h3>
                <p className="mt-1 whitespace-pre-line text-sm leading-relaxed text-foreground">
                  {thesis.bull}
                </p>
              </div>
            )}
            {thesis.bear && (
              <div className="mt-3" data-testid="thesis-bear-case">
                <h3 className="text-xs font-medium text-bear">Bear case</h3>
                <p className="mt-1 whitespace-pre-line text-sm leading-relaxed text-foreground">
                  {thesis.bear}
                </p>
              </div>
            )}
            {!thesis.summary && !thesis.bull && !thesis.bear && (
              <p className="mt-3 text-sm leading-relaxed text-foreground">No thesis recorded.</p>
            )}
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
              Recorded {formatDateIST(lesson.created_at)}
            </p>
          </Panel>
        )}
      </div>
    </div>
  );
}

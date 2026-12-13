"use client";

import { useAuthReady } from "@/lib/auth-ready-context";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { ArrowLeft, Download, FileText, Loader2, Mail, Radio } from "lucide-react";
import { useMemo, useRef, useState, useEffect } from "react";

import { ConfidenceMeter } from "@/components/confidence-meter";
import { StubModeBanner } from "@/components/stub-mode-banner";
import { RunApprovalBanner } from "@/components/war-room/run-approval-banner";
import { TrustPanel } from "@/components/trust-panel";
import { AgentStepFeed } from "@/components/war-room/agent-step-feed";
import { DebateFeed } from "@/components/war-room/debate-feed";
import { HitlReviewPanel } from "@/components/war-room/hitl-review-panel";
import { PmDecisionCard } from "@/components/war-room/pm-decision-card";
import { ProvenanceDrawer } from "@/components/war-room/provenance-drawer";
import { ResearchRecordPanel } from "@/components/war-room/research-record-panel";
import { Button } from "@/components/ui/button";
import { Panel } from "@/components/ui/panel";
import {
  downloadReport,
  generateReport,
  getAnalysisRun,
  getAnalysisRunClaims,
  getAnalysisRunTimeline,
  getJournalDecisions,
  sendReport,
} from "@/lib/api";
import { useRunStream } from "@/hooks/use-run-stream";
import { ShippedToIcButton } from "@/components/war-room/shipped-to-ic-button";
import {
  secondsBetween,
  trackAnalysisRunCompleted,
  trackProvenanceClaimViewed,
  trackReportDownloaded,
  trackReportGenerated,
} from "@/lib/analytics";
import type { Claim, Report, RunEvent } from "@/lib/types";
import { RUN_STATUS_PILL_STYLES } from "@/lib/types";
import { cn } from "@/lib/utils";

interface WarRoomRunViewProps {
  runId: string;
}

function reportDeliveryMessage(provider: string | null | undefined, email: string): string {
  if (provider === "agentmail") {
    return `Report email queued to ${email} via AgentMail.`;
  }
  if (provider === "webhook") {
    return `Report notification queued to your alert webhook for ${email}. Download link included.`;
  }
  if (provider === "stub") {
    return `Email delivery is not configured. Download the PDF above, or set AGENTMAIL_API_KEY (shared with CampaignForge).`;
  }
  return `Report email queued to ${email}.`;
}

function parseQueuedEmailStatus(emailStatus: string | null | undefined): string | null {
  if (!emailStatus?.startsWith("queued")) {
    return null;
  }
  const [, provider] = emailStatus.split(":", 2);
  return provider || null;
}

function StatusPill({ status }: { status: string }) {
  return (
    <span
      data-testid="run-status"
      className={cn(
        "inline-flex items-center rounded-full px-2.5 py-0.5 text-[11px] font-medium uppercase tracking-wide ring-1",
        RUN_STATUS_PILL_STYLES[status] ?? RUN_STATUS_PILL_STYLES.pending,
      )}
    >
      {status.replace(/_/g, " ")}
    </span>
  );
}

export function WarRoomRunView({ runId }: WarRoomRunViewProps) {
  const queryClient = useQueryClient();
  const { isLoaded: authLoaded, isSignedIn } = useAuthReady();
  const { events, connected, error: streamError } = useRunStream(
    runId,
    authLoaded && !!isSignedIn,
  );
  const [drawerClaim, setDrawerClaim] = useState<Claim | null>(null);
  const [report, setReport] = useState<Report | null>(null);
  const [reportDownloadError, setReportDownloadError] = useState<string | null>(null);
  const [reportEmailStatus, setReportEmailStatus] = useState<string | null>(null);
  const [sendEmailPending, setSendEmailPending] = useState(false);
  const completedTracked = useRef(false);

  const runQuery = useQuery({
    queryKey: ["analysis-run", runId],
    queryFn: () => getAnalysisRun(runId),
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      if (status === "completed" || status === "failed") return false;
      return 3000;
    },
  });

  const claimsQuery = useQuery({
    queryKey: ["analysis-run-claims", runId],
    queryFn: () => getAnalysisRunClaims(runId),
    refetchInterval: runQuery.data?.status === "completed" ? false : 5000,
    // Fetch in parallel with the run instead of waiting for it (QA D8); a finished
    // run's claims never change.
    staleTime: runQuery.data?.status === "completed" ? Number.POSITIVE_INFINITY : 0,
  });

  const timelineQuery = useQuery({
    queryKey: ["analysis-run-timeline", runId],
    queryFn: () => getAnalysisRunTimeline(runId),
    // Start alongside the run fetch (QA D8). Skip only once the run is known to be
    // live, where the SSE stream is the source; a finished timeline never changes.
    enabled: !runQuery.data || !["pending", "running"].includes(runQuery.data.status),
    staleTime:
      runQuery.data?.status === "completed" || runQuery.data?.status === "failed"
        ? Number.POSITIVE_INFINITY
        : 0,
  });

  const journalQuery = useQuery({
    queryKey: ["journal-decisions"],
    queryFn: getJournalDecisions,
    enabled: runQuery.data?.status === "completed",
  });

  const reportMutation = useMutation({
    mutationFn: () => generateReport(runId, { format: "pdf" }),
    onSuccess: (data) => {
      setReport(data);
      if (data.email_status?.startsWith("queued")) {
        const provider = parseQueuedEmailStatus(data.email_status);
        setReportEmailStatus(
          reportDeliveryMessage(provider, "your inbox"),
        );
      }
    },
  });

  const run = runQuery.data;
  const dataMode =
    run?.mode === "stub" || run?.mode === "degraded" ? run.mode : null;
  const isTerminal = run?.status === "completed" || run?.status === "failed";
  const isAwaitingReview = run?.status === "awaiting_review";
  const isReportable =
    run?.status === "completed" || run?.status === "awaiting_review";

  const displayEvents = useMemo((): RunEvent[] => {
    if (!isTerminal && !isAwaitingReview) return events;
    const timeline = timelineQuery.data ?? [];
    if (timeline.length > 0) return timeline;
    return events;
  }, [events, timelineQuery.data, isTerminal, isAwaitingReview]);

  const completeEvent = displayEvents.find((e) => e.type === "run_complete");
  const failedEvent = displayEvents.find((e) => e.type === "run_failed");
  const conviction = completeEvent?.conviction ?? run?.conviction ?? null;
  const confidenceBand =
    run?.confidence_band ??
    completeEvent?.confidence_band ??
    displayEvents.find((e) => e.type === "awaiting_review")?.confidence_band ??
    null;

  useEffect(() => {
    const awaitingEvent = events.find((e) => e.type === "awaiting_review");
    if (awaitingEvent) {
      void queryClient.invalidateQueries({ queryKey: ["analysis-run", runId] });
    }
  }, [events, queryClient, runId]);

  // Claims poll only while the run is in flight, so a run that finishes inside
  // one poll interval leaves the last (empty) response cached and the trust
  // panel blank until a reload. Refetch once on the terminal transition.
  useEffect(() => {
    if (!isTerminal && !isAwaitingReview) return;
    void queryClient.invalidateQueries({ queryKey: ["analysis-run-claims", runId] });
  }, [isTerminal, isAwaitingReview, queryClient, runId]);

  const journalDecision = useMemo(
    () => journalQuery.data?.find((d) => d.analysis_run_id === runId) ?? null,
    [journalQuery.data, runId],
  );

  useEffect(() => {
    if (
      completedTracked.current ||
      run?.status !== "completed" ||
      !run.ticker_symbol
    ) {
      return;
    }
    completedTracked.current = true;
    void queryClient.invalidateQueries({ queryKey: ["analysis-runs"] });
    trackAnalysisRunCompleted({
      run_id: runId,
      ticker: run.ticker_symbol,
      mode: run.mode,
      conviction: run.conviction,
      time_to_thesis_seconds: secondsBetween(run.started_at, run.completed_at),
      cost_usd: run.cost_usd,
      claim_count: claimsQuery.data?.length ?? 0,
    });
  }, [run, runId, claimsQuery.data, queryClient]);

  function handleClaimSelect(claim: Claim) {
    setDrawerClaim(claim);
    trackProvenanceClaimViewed({
      run_id: runId,
      claim_id: claim.id,
      agent: claim.agent,
      evidence_count: claim.evidence_ids.length,
    });
  }

  return (
    <div className="space-y-6">
      <div className="animate-in flex flex-wrap items-start justify-between gap-6">
        <div>
          <Link
            href="/war-room"
            className="inline-flex items-center gap-1.5 text-xs font-medium text-muted-foreground transition-colors hover:text-accent"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            New run
          </Link>
          <div className="mt-3 flex flex-wrap items-center gap-3">
            <h1
              data-testid="run-ticker"
              className="font-display text-3xl font-medium tracking-tight"
            >
              {run?.ticker_symbol ?? "…"}
            </h1>
            {run && <StatusPill status={run.status} />}
            {connected && !isTerminal && (
              <span
                data-testid="run-live-indicator"
                className="inline-flex items-center gap-1.5 rounded-full bg-success/10 px-2.5 py-0.5 text-[11px] font-medium uppercase tracking-wide text-success"
              >
                <Radio className="h-3 w-3 animate-pulse" />
                Live
              </span>
            )}
          </div>
          <p className="mt-2 font-mono text-xs text-muted-foreground">{runId}</p>
        </div>
        <ConfidenceMeter
          conviction={conviction}
          confidenceBand={confidenceBand}
          className="w-full sm:w-72"
        />
      </div>

      {dataMode && <StubModeBanner mode={dataMode} dataQuality={run?.data_quality} />}
      <RunApprovalBanner run={run} />

      {runQuery.isError && (
        <Panel className="border-destructive/30 bg-destructive/5 text-sm text-destructive">
          Could not load run — check your dev auth token in Settings.
        </Panel>
      )}
      {streamError && !isTerminal && (
        <Panel className="border-destructive/30 bg-destructive/5 text-sm text-destructive">
          Stream error: {streamError}
        </Panel>
      )}

      {isAwaitingReview && <HitlReviewPanel runId={runId} />}

      {isTerminal && run?.status === "failed" && (
        <Panel className="border-destructive/30 bg-destructive/5 text-sm text-destructive">
          <p className="font-medium">Analysis failed</p>
          <p className="mt-1 text-destructive/90">
            {run.error_message ?? failedEvent?.error ?? "The worker could not complete this run."}
          </p>
          <p className="mt-3 text-muted-foreground">
            Start a new run from{" "}
            <Link href="/war-room" className="text-accent hover:underline">
              War Room
            </Link>
            . If this keeps happening, check worker logs on Fly.
          </p>
        </Panel>
      )}

      {isTerminal && run?.status === "completed" && (
        <PmDecisionCard
          run={run}
          claims={claimsQuery.data ?? []}
          events={displayEvents}
          journalDecision={journalDecision}
        />
      )}

      {isTerminal && run?.status === "completed" && (
        <Panel className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="font-display text-base font-medium">Ship to committee</h2>
            <p className="text-sm text-muted-foreground">
              Mark when this thesis goes to IC or a client — tracks adoption for your firm.
            </p>
          </div>
          <ShippedToIcButton
            runId={runId}
            decisionId={journalDecision?.id}
            ticker={run.ticker_symbol}
            action={journalDecision?.action ?? "hold"}
            conviction={conviction}
            shippedTo={journalDecision?.shipped_to}
          />
        </Panel>
      )}

      {isReportable && (
        <Panel className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-start gap-3">
            <FileText className="mt-0.5 h-5 w-5 text-accent" />
            <div>
              <h2 className="font-display text-base font-medium">Investment report</h2>
              <p className="text-sm text-muted-foreground">
                {isAwaitingReview
                  ? "Generate a draft PDF thesis while awaiting PM review — watermarked and evidence-cited."
                  : "Generate a cited PDF report with watermark for audit trail."}
              </p>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            {report && (
              <>
                <button
                  type="button"
                  data-testid="download-report-link"
                  onClick={async () => {
                    setReportDownloadError(null);
                    try {
                      await downloadReport(report, run.ticker_symbol);
                      trackReportDownloaded({
                        run_id: runId,
                        ticker: run.ticker_symbol,
                      });
                    } catch (error) {
                      setReportDownloadError(
                        error instanceof Error ? error.message : "Report download failed",
                      );
                    }
                  }}
                  className="inline-flex items-center gap-2 text-sm font-medium text-accent hover:underline"
                >
                  <Download className="h-4 w-4" />
                  Download PDF
                </button>
                <Button
                  variant="secondary"
                  data-testid="send-report-button"
                  disabled={sendEmailPending}
                  onClick={async () => {
                    setReportEmailStatus(null);
                    setSendEmailPending(true);
                    try {
                      const result = await sendReport(report.id);
                      setReportEmailStatus(
                        reportDeliveryMessage(result.provider, result.email),
                      );
                    } catch (error) {
                      setReportEmailStatus(
                        error instanceof Error ? error.message : "Failed to queue report email",
                      );
                    } finally {
                      setSendEmailPending(false);
                    }
                  }}
                >
                  {sendEmailPending ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <Mail className="h-4 w-4" />
                  )}
                  Email PDF
                </Button>
              </>
            )}
            <Button
              variant="secondary"
              data-testid="generate-report-button"
              disabled={reportMutation.isPending || !!report}
              onClick={() => {
                const ticker = run?.ticker_symbol;
                reportMutation.mutate(undefined, {
                  onSuccess: () => {
                    if (ticker) {
                      trackReportGenerated({ run_id: runId, ticker });
                    }
                  },
                });
              }}
            >
              {reportMutation.isPending ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Generating…
                </>
              ) : report ? (
                "Report ready"
              ) : (
                "Generate PDF"
              )}
            </Button>
          </div>
          {reportMutation.isError && (
            <p className="w-full text-sm text-destructive">
              {reportMutation.error instanceof Error
                ? reportMutation.error.message
                : "Report generation failed"}
            </p>
          )}
          {reportDownloadError && (
            <p className="w-full text-sm text-destructive">{reportDownloadError}</p>
          )}
          {reportEmailStatus && (
            <p
              data-testid="report-email-status"
              className="w-full text-sm text-muted-foreground"
            >
              {reportEmailStatus}
            </p>
          )}
        </Panel>
      )}

      {run?.status === "completed" && (
        <ResearchRecordPanel runId={runId} ticker={run.ticker_symbol} />
      )}

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_340px]">
        <div className="space-y-6">
          <AgentStepFeed events={displayEvents} />
          <DebateFeed events={displayEvents} runStatus={run?.status} />
        </div>
        <TrustPanel
          claims={claimsQuery.data ?? []}
          selectedId={drawerClaim?.id ?? null}
          onClaimSelect={handleClaimSelect}
          credibilityScores={run?.credibility_scores}
          // No evidence-quality band until the decision exists (QA D14).
          confidenceBand={conviction != null ? confidenceBand : null}
          contradictions={run?.contradictions}
        />
      </div>

      <ProvenanceDrawer
        claim={drawerClaim}
        open={drawerClaim != null}
        onClose={() => setDrawerClaim(null)}
        ticker={run?.ticker_symbol}
        credibilityScores={run?.credibility_scores}
      />
    </div>
  );
}

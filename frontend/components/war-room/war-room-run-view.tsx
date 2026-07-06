"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { ArrowLeft, Radio } from "lucide-react";

import { ConfidenceMeter } from "@/components/confidence-meter";
import { StubModeBanner } from "@/components/stub-mode-banner";
import { TrustPanel } from "@/components/trust-panel";
import { AgentStepFeed } from "@/components/war-room/agent-step-feed";
import { DebateFeed } from "@/components/war-room/debate-feed";
import { Panel } from "@/components/ui/panel";
import { getAnalysisRun, getAnalysisRunClaims } from "@/lib/api";
import { useRunStream } from "@/hooks/use-run-stream";
import { cn } from "@/lib/utils";

interface WarRoomRunViewProps {
  runId: string;
}

function StatusPill({ status }: { status: string }) {
  const styles: Record<string, string> = {
    completed: "bg-success/15 text-success ring-success/30",
    failed: "bg-destructive/15 text-destructive ring-destructive/30",
    running: "bg-accent/15 text-accent ring-accent/30",
    pending: "bg-surface-raised text-muted-foreground ring-border/60",
  };
  return (
    <span
      data-testid="run-status"
      className={cn(
        "inline-flex items-center rounded-full px-2.5 py-0.5 text-[11px] font-medium uppercase tracking-wide ring-1",
        styles[status] ?? styles.pending,
      )}
    >
      {status}
    </span>
  );
}

export function WarRoomRunView({ runId }: WarRoomRunViewProps) {
  const { events, connected, error: streamError } = useRunStream(runId);

  const runQuery = useQuery({
    queryKey: ["analysis-run", runId],
    queryFn: () => getAnalysisRun(runId),
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return status === "completed" || status === "failed" ? false : 3000;
    },
  });

  const claimsQuery = useQuery({
    queryKey: ["analysis-run-claims", runId],
    queryFn: () => getAnalysisRunClaims(runId),
    refetchInterval: runQuery.data?.status === "completed" ? false : 5000,
    enabled: !!runQuery.data,
  });

  const run = runQuery.data;
  const completeEvent = events.find((e) => e.type === "run_complete");
  const conviction = completeEvent?.conviction ?? run?.conviction ?? null;
  const isStub = run?.mode === "stub";
  const isTerminal = run?.status === "completed" || run?.status === "failed";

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
            <h1 data-testid="run-ticker" className="font-display text-3xl font-medium tracking-tight">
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
        <ConfidenceMeter conviction={conviction} className="w-full sm:w-72" />
      </div>

      {isStub && <StubModeBanner />}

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

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_340px]">
        <div className="space-y-6">
          <AgentStepFeed events={events} />
          <DebateFeed events={events} />
        </div>
        <TrustPanel claims={claimsQuery.data ?? []} />
      </div>
    </div>
  );
}

"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { ConfidenceMeter } from "@/components/confidence-meter";
import { StubModeBanner } from "@/components/stub-mode-banner";
import { TrustPanel } from "@/components/trust-panel";
import { AgentStepFeed } from "@/components/war-room/agent-step-feed";
import { DebateFeed } from "@/components/war-room/debate-feed";
import { getAnalysisRun, getAnalysisRunClaims } from "@/lib/api";
import { useRunStream } from "@/hooks/use-run-stream";

interface WarRoomRunViewProps {
  runId: string;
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
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <Link
            href="/war-room"
            className="text-xs text-muted-foreground hover:text-foreground"
          >
            ← New run
          </Link>
          <h1 className="mt-1 text-2xl font-semibold">
            {run?.ticker_symbol ?? "…"}{" "}
            <span className="text-base font-normal text-muted-foreground">War Room</span>
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Run <span className="font-mono text-xs">{runId}</span>
            {run && (
              <>
                {" "}
                · <span className="capitalize">{run.status}</span>
              </>
            )}
            {connected && !isTerminal && (
              <span className="ml-2 inline-flex items-center gap-1 text-success">
                <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-success" />
                live
              </span>
            )}
          </p>
        </div>
        <ConfidenceMeter conviction={conviction} className="w-full sm:w-64" />
      </div>

      {isStub && <StubModeBanner />}

      {runQuery.isError && (
        <p className="text-sm text-destructive">Could not load run — check auth token.</p>
      )}
      {streamError && !isTerminal && (
        <p className="text-sm text-destructive">Stream: {streamError}</p>
      )}

      <div className="grid gap-6 lg:grid-cols-[1fr_320px]">
        <div className="space-y-6">
          <AgentStepFeed events={events} />
          <DebateFeed events={events} />
        </div>
        <TrustPanel claims={claimsQuery.data ?? []} />
      </div>

      <p className="text-xs text-muted-foreground">
        Not investment advice. Research tooling only.
      </p>
    </div>
  );
}

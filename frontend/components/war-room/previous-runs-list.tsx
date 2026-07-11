"use client";

import { useApiReady, useAuthReady } from "@/lib/auth-ready-context";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { History } from "lucide-react";

import { Panel } from "@/components/ui/panel";
import { ApiRequestError, listAnalysisRuns, retryAnalysisRun } from "@/lib/api";
import { RUN_STATUS_PILL_STYLES } from "@/lib/types";
import { cn } from "@/lib/utils";

function StatusPill({ status }: { status: string }) {
  return (
    <span
      className={cn(
        "inline-flex rounded-full px-2 py-0.5 text-[10px] font-medium uppercase tracking-wide ring-1",
        RUN_STATUS_PILL_STYLES[status] ?? RUN_STATUS_PILL_STYLES.pending,
      )}
    >
      {status.replace(/_/g, " ")}
    </span>
  );
}

function formatRunDate(iso: string): string {
  return new Date(iso).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function PreviousRunsList() {
  const { isLoaded, isSignedIn, hasOrganization, clerkEnabled } = useAuthReady();
  const apiReady = useApiReady();
  const queryClient = useQueryClient();

  const runsQuery = useQuery({
    queryKey: ["analysis-runs"],
    queryFn: () => listAnalysisRuns({ limit: 50 }),
    enabled: apiReady,
    retry: 1,
    refetchInterval: (query) => {
      const items = query.state.data?.items ?? [];
      const hasActive = items.some((run) =>
        ["pending", "running", "awaiting_review"].includes(run.status),
      );
      return hasActive ? 5000 : false;
    },
  });

  const retryMutation = useMutation({
    mutationFn: (runId: string) => retryAnalysisRun(runId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["analysis-runs"] });
    },
  });

  const runs = runsQuery.data?.items ?? [];
  const total = runsQuery.data?.total ?? 0;
  const loadError =
    runsQuery.error instanceof ApiRequestError
      ? runsQuery.error.message
      : runsQuery.error instanceof Error
        ? runsQuery.error.message
        : null;

  return (
    <Panel
      padding={false}
      className="animate-in animate-in-delay-2 mt-8 overflow-hidden"
      data-testid="previous-runs-list"
    >
      <div className="flex items-center justify-between border-b border-border/60 px-5 py-4">
        <div>
          <h2 className="font-display text-lg font-medium">Previous runs</h2>
          <p className="text-sm text-muted-foreground">
            {total > 0
              ? `${total} run${total === 1 ? "" : "s"} in your org`
              : "Reopen any past War Room session"}
          </p>
        </div>
        <History className="h-5 w-5 text-muted" />
      </div>

      <div className="overflow-x-auto">
        <table className="w-full min-w-[640px] text-left text-sm">
          <thead className="bg-surface-raised/50 text-[11px] uppercase tracking-[0.12em] text-muted-foreground">
            <tr>
              <th className="px-5 py-3 font-medium">Ticker</th>
              <th className="px-5 py-3 font-medium">Status</th>
              <th className="px-5 py-3 font-medium">Conviction</th>
              <th className="px-5 py-3 font-medium">Started</th>
              <th className="px-5 py-3 font-medium">Mode</th>
              <th className="px-5 py-3 font-medium" />
            </tr>
          </thead>
          <tbody className="divide-y divide-border/40">
            {!isLoaded ? (
              <tr>
                <td colSpan={6} className="px-5 py-12 text-center text-muted-foreground">
                  Loading account…
                </td>
              </tr>
            ) : clerkEnabled && isSignedIn && !hasOrganization ? (
              <tr>
                <td colSpan={6} className="px-5 py-12 text-center">
                  <p className="text-muted-foreground">Select an organization to view run history.</p>
                  <p className="mt-1 text-xs text-muted">
                    Use the org switcher in the sidebar — runs are scoped to your active Clerk org.
                  </p>
                </td>
              </tr>
            ) : clerkEnabled && !isSignedIn ? (
              <tr>
                <td colSpan={6} className="px-5 py-12 text-center">
                  <p className="text-muted-foreground">Sign in to view your org&apos;s run history.</p>
                  <Link href="/sign-in" className="mt-2 inline-block text-xs font-medium text-accent hover:underline">
                    Sign in
                  </Link>
                </td>
              </tr>
            ) : runsQuery.isLoading ? (
              <tr>
                <td colSpan={6} className="px-5 py-12 text-center text-muted-foreground">
                  Loading runs…
                </td>
              </tr>
            ) : runsQuery.isError ? (
              <tr>
                <td colSpan={6} className="px-5 py-12 text-center">
                  <p className="text-muted-foreground">Could not load previous runs.</p>
                  {loadError ? (
                    <p className="mt-1 text-xs text-destructive/90">{loadError}</p>
                  ) : null}
                </td>
              </tr>
            ) : runs.length === 0 ? (
              <tr>
                <td colSpan={6} className="px-5 py-12 text-center">
                  <p className="text-muted-foreground">No runs yet.</p>
                  <p className="mt-1 text-xs text-muted">
                    Launch your first analysis above — it will appear here when done.
                  </p>
                </td>
              </tr>
            ) : (
              runs.map((run) => (
                <tr
                  key={run.id}
                  data-testid="previous-run-row"
                  className="transition-colors hover:bg-surface-raised/40"
                >
                  <td className="px-5 py-4 font-mono font-medium text-foreground">
                    {run.ticker_symbol}
                  </td>
                  <td className="px-5 py-4">
                    <StatusPill status={run.status} />
                    {run.error_message ? (
                      <p
                        className="mt-1 max-w-xs truncate text-xs text-destructive/90"
                        title={run.error_message}
                      >
                        {run.error_message}
                      </p>
                    ) : null}
                  </td>
                  <td className="px-5 py-4 font-mono tabular-nums text-muted-foreground">
                    {run.conviction != null ? `${Math.round(run.conviction * 100)}%` : "—"}
                  </td>
                  <td className="px-5 py-4 text-muted-foreground">
                    {formatRunDate(run.started_at)}
                  </td>
                  <td className="px-5 py-4 uppercase text-[11px] tracking-wide text-muted-foreground">
                    {run.mode}
                  </td>
                  <td className="px-5 py-4 text-right">
                    <div className="flex items-center justify-end gap-3">
                      {(run.status === "pending" || run.status === "failed") && (
                        <button
                          type="button"
                          data-testid="previous-run-retry"
                          disabled={retryMutation.isPending}
                          onClick={() => retryMutation.mutate(run.id)}
                          className="text-xs font-medium text-muted-foreground hover:text-foreground disabled:opacity-50"
                        >
                          Retry
                        </button>
                      )}
                      <Link
                        href={`/war-room/${run.id}`}
                        data-testid="previous-run-open"
                        className="text-xs font-medium text-accent hover:underline"
                      >
                        Open
                      </Link>
                    </div>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}

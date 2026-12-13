"use client";

import { useApiReady, useAuthReady } from "@/lib/auth-ready-context";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { History } from "lucide-react";

import { Panel } from "@/components/ui/panel";
import { ApiRequestError, getAuthMe, listAnalysisRuns, retryAnalysisRun } from "@/lib/api";
import { RUNS_PAGE_SIZE, runCountsLabel, runErrorSummary } from "@/lib/run-errors";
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

/** DD/MM/YYYY HH:mm in IST, 24-hour. */
function formatRunDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "—";
  return date
    .toLocaleString("en-GB", {
      timeZone: "Asia/Kolkata",
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    })
    .replace(",", "");
}

function RunError({ message, showDetails }: { message: string; showDetails: boolean }) {
  return (
    <div className="mt-1 max-w-xs">
      <p data-testid="previous-run-error" className="text-xs text-destructive/90">
        {runErrorSummary(message)}
      </p>
      {showDetails ? (
        <details data-testid="previous-run-error-details" className="mt-1 text-[11px]">
          <summary className="cursor-pointer text-muted-foreground hover:text-foreground">
            Details
          </summary>
          <pre className="mt-1 max-h-40 overflow-auto whitespace-pre-wrap break-words rounded bg-surface-raised/60 p-2 font-mono text-[10px] text-muted-foreground">
            {message}
          </pre>
        </details>
      ) : null}
    </div>
  );
}

export function PreviousRunsList() {
  const { isLoaded, isSignedIn, hasOrganization, clerkEnabled } = useAuthReady();
  const apiReady = useApiReady();
  const queryClient = useQueryClient();
  // Failed runs are hidden by default (QA D5), never deleted.
  const [hideFailed, setHideFailed] = useState(true);
  const [page, setPage] = useState(0);

  const meQuery = useQuery({
    queryKey: ["auth", "me"],
    queryFn: getAuthMe,
    enabled: apiReady,
    retry: 1,
  });
  const isAdmin = meQuery.data?.role === "admin";

  const runsQuery = useQuery({
    queryKey: ["analysis-runs", { hideFailed, page }],
    queryFn: () =>
      listAnalysisRuns({
        limit: RUNS_PAGE_SIZE,
        offset: page * RUNS_PAGE_SIZE,
        includeFailed: !hideFailed,
      }),
    enabled: apiReady,
    placeholderData: keepPreviousData,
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
  const statusCounts = runsQuery.data?.status_counts;
  const failedCount = statusCounts?.failed ?? 0;
  const countsLabel = runsQuery.isSuccess
    ? (runCountsLabel(statusCounts) ??
      (total > 0 ? `${total} run${total === 1 ? "" : "s"} in your org` : null))
    : null;
  const pageCount = Math.max(1, Math.ceil(total / RUNS_PAGE_SIZE));
  const firstRow = total === 0 ? 0 : page * RUNS_PAGE_SIZE + 1;
  const lastRow = Math.min(total, (page + 1) * RUNS_PAGE_SIZE);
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
          <p className="text-sm text-muted-foreground" data-testid="previous-runs-count">
            {countsLabel ?? "Reopen any past War Room session"}
          </p>
        </div>
        <div className="flex items-center gap-4">
          <label className="flex cursor-pointer items-center gap-2 text-xs text-muted-foreground">
            <input
              type="checkbox"
              data-testid="previous-runs-hide-failed"
              checked={hideFailed}
              onChange={(e) => {
                setHideFailed(e.target.checked);
                setPage(0);
              }}
              className="h-3.5 w-3.5 accent-accent"
            />
            Hide failed runs{failedCount > 0 ? ` (${failedCount})` : ""}
          </label>
          <History className="h-5 w-5 text-muted" />
        </div>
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
            ) : !apiReady ? (
              <tr>
                <td colSpan={6} className="px-5 py-12 text-center text-muted-foreground">
                  Sign in to view your org&apos;s run history.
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
                    {run.status === "failed" || run.error_message ? (
                      <RunError message={run.error_message ?? ""} showDetails={isAdmin} />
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
      {runsQuery.isSuccess && total > RUNS_PAGE_SIZE ? (
        <div
          data-testid="previous-runs-pagination"
          className="flex items-center justify-between border-t border-border/60 px-5 py-3 text-xs text-muted-foreground"
        >
          <span data-testid="previous-runs-range">
            {firstRow}–{lastRow} of {total}
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              data-testid="previous-runs-prev"
              disabled={page === 0}
              onClick={() => setPage((p) => Math.max(0, p - 1))}
              className="rounded-md px-2 py-1 font-medium hover:bg-surface-raised disabled:opacity-40"
            >
              Previous
            </button>
            <span className="tabular-nums">
              {page + 1} / {pageCount}
            </span>
            <button
              type="button"
              data-testid="previous-runs-next"
              disabled={page + 1 >= pageCount}
              onClick={() => setPage((p) => p + 1)}
              className="rounded-md px-2 py-1 font-medium hover:bg-surface-raised disabled:opacity-40"
            >
              Next
            </button>
          </div>
        </div>
      ) : null}
    </Panel>
  );
}

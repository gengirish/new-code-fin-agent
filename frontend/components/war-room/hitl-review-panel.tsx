"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Loader2, UserCheck } from "lucide-react";
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { Panel, PanelHeader } from "@/components/ui/panel";
import { ApiRequestError, getAnalysisRunInterrupt, resumeAnalysisRun } from "@/lib/api";
import { cn } from "@/lib/utils";

interface HitlReviewPanelProps {
  runId: string;
}

// Every rating the API accepts, so a draft of "overweight" is shown as itself.
const ACTION_OPTIONS = ["buy", "overweight", "hold", "underweight", "sell"] as const;

function stanceTone(stance: string): string {
  if (stance === "bullish") return "text-bull";
  if (stance === "bearish") return "text-bear";
  return "text-muted-foreground";
}

export function HitlReviewPanel({ runId }: HitlReviewPanelProps) {
  const queryClient = useQueryClient();
  const [action, setAction] = useState("hold");
  const [conviction, setConviction] = useState(0.5);
  const [thesisOverride, setThesisOverride] = useState("");
  const [notes, setNotes] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [initialized, setInitialized] = useState(false);

  const interruptQuery = useQuery({
    queryKey: ["analysis-run-interrupt", runId],
    queryFn: () => getAnalysisRunInterrupt(runId),
    // The interrupt is frozen until someone resumes the run, so fetch it once (QA D8).
    // It used to poll every 5 s, and each call deserialised the full checkpoint.
    // The run query (which does poll) unmounts this panel once the status moves on.
    staleTime: Number.POSITIVE_INFINITY,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
  });

  const interrupt = interruptQuery.data;

  useEffect(() => {
    if (!interrupt || initialized) return;
    const draft = interrupt.draft_decision;
    if (draft && typeof draft.action === "string") {
      setAction(draft.action.toLowerCase());
    }
    if (draft && typeof draft.confidence === "number") {
      setConviction(draft.confidence);
    }
    setInitialized(true);
  }, [interrupt, initialized]);

  const resumeMutation = useMutation({
    mutationFn: () =>
      resumeAnalysisRun(runId, {
        action,
        conviction,
        thesis_override: thesisOverride.trim() || null,
        notes: notes.trim() || null,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["analysis-run", runId] });
      void queryClient.invalidateQueries({ queryKey: ["analysis-run-claims", runId] });
      void queryClient.invalidateQueries({ queryKey: ["analysis-run-interrupt", runId] });
    },
    onError: (err) => {
      if (err instanceof ApiRequestError) {
        setError(err.message);
      } else {
        setError("Failed to resume analysis run");
      }
    },
  });

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    resumeMutation.mutate();
  }

  const convictionPct = Math.round(conviction * 100);
  const draft = interrupt?.draft_decision;
  const draftAction =
    draft && typeof draft.action === "string" ? draft.action.toLowerCase() : null;
  const draftConvictionPct =
    draft && typeof draft.confidence === "number" ? Math.round(draft.confidence * 100) : null;
  const changedAction = draftAction !== null && action !== draftAction;
  const changedConviction = draftConvictionPct !== null && convictionPct !== draftConvictionPct;
  const isOverride = changedAction || changedConviction;

  return (
    <Panel data-testid="hitl-review-panel" className="border-warning/30 bg-warning/5">
      <PanelHeader
        title="Human review required"
        description="The workflow paused before portfolio manager synthesis. Review the debate and approve or override the draft decision."
      />

      {interruptQuery.isLoading && (
        <div className="flex items-center gap-2 text-sm text-muted-foreground">
          <Loader2 className="h-4 w-4 animate-spin" />
          Loading interrupt state…
        </div>
      )}

      {interruptQuery.isError && (
        <p className="text-sm text-destructive">
          {interruptQuery.error instanceof Error
            ? interruptQuery.error.message
            : "Could not load review state"}
        </p>
      )}

      {interrupt && (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-warning/10 px-2.5 py-0.5 font-medium uppercase tracking-wide text-warning ring-1 ring-warning/25">
              <AlertTriangle className="h-3 w-3" />
              Awaiting review
            </span>
            {interrupt.pending_nodes.length > 0 && (
              <span className="font-mono">
                Pending: {interrupt.pending_nodes.join(", ")}
              </span>
            )}
            <span>{interrupt.claim_count} claims</span>
          </div>

          <div className="grid gap-4 md:grid-cols-2">
            {interrupt.bull_thesis && (
              <div className="rounded-lg border border-border/50 bg-background/40 p-4">
                <h3 className="text-[11px] font-medium uppercase tracking-[0.12em] text-bull">
                  Bull thesis
                </h3>
                <p className="mt-2 text-sm leading-relaxed text-foreground">
                  {interrupt.bull_thesis}
                </p>
              </div>
            )}
            {interrupt.bear_thesis && (
              <div className="rounded-lg border border-border/50 bg-background/40 p-4">
                <h3 className="text-[11px] font-medium uppercase tracking-[0.12em] text-bear">
                  Bear thesis
                </h3>
                <p className="mt-2 text-sm leading-relaxed text-foreground">
                  {interrupt.bear_thesis}
                </p>
              </div>
            )}
          </div>

          {interrupt.risk_assessment && (
            <div className="rounded-lg border border-border/50 bg-background/40 p-4">
              <h3 className="text-[11px] font-medium uppercase tracking-[0.12em] text-muted-foreground">
                Risk assessment
              </h3>
              <p className="mt-2 text-sm leading-relaxed text-foreground">
                {interrupt.risk_assessment}
              </p>
            </div>
          )}

          {interrupt.claims_preview.length > 0 && (
            <div>
              <h3 className="text-[11px] font-medium uppercase tracking-[0.12em] text-muted-foreground">
                Claims preview
              </h3>
              <ul className="mt-3 max-h-48 space-y-2 overflow-y-auto">
                {interrupt.claims_preview.map((claim, index) => (
                  <li
                    key={`${claim.agent}-${index}`}
                    className="rounded-lg border border-border/50 bg-background/60 px-3 py-2"
                  >
                    <p
                      className={cn(
                        "text-[10px] font-medium uppercase tracking-[0.12em]",
                        stanceTone(claim.stance),
                      )}
                    >
                      {claim.agent} · {claim.stance}
                    </p>
                    <p className="mt-1 text-sm text-foreground">{claim.text}</p>
                  </li>
                ))}
              </ul>
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4 border-t border-border/60 pt-5">
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label
                  htmlFor="hitl-action"
                  className="text-[11px] font-medium uppercase tracking-[0.12em] text-muted-foreground"
                >
                  Action
                </label>
                <select
                  id="hitl-action"
                  value={action}
                  onChange={(e) => setAction(e.target.value)}
                  disabled={resumeMutation.isPending}
                  className="mt-2 w-full rounded-lg border border-border/80 bg-background px-3 py-2 text-sm outline-none ring-accent focus:ring-1"
                >
                  {ACTION_OPTIONS.map((opt) => (
                    <option key={opt} value={opt}>
                      {opt}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label
                  htmlFor="hitl-conviction"
                  className="text-[11px] font-medium uppercase tracking-[0.12em] text-muted-foreground"
                >
                  Conviction ({convictionPct}%)
                </label>
                <input
                  id="hitl-conviction"
                  type="range"
                  min={0}
                  max={100}
                  value={convictionPct}
                  onChange={(e) => setConviction(Number(e.target.value) / 100)}
                  disabled={resumeMutation.isPending}
                  className="mt-3 w-full accent-accent"
                />
              </div>
            </div>

            <div>
              <label
                htmlFor="hitl-thesis"
                className="text-[11px] font-medium uppercase tracking-[0.12em] text-muted-foreground"
              >
                Thesis override (optional)
              </label>
              <textarea
                id="hitl-thesis"
                value={thesisOverride}
                onChange={(e) => setThesisOverride(e.target.value)}
                placeholder="Override the synthesized thesis before PM finalizes…"
                rows={3}
                disabled={resumeMutation.isPending}
                className="mt-2 w-full rounded-lg border border-border/60 bg-background px-3 py-2 text-sm outline-none ring-accent focus:ring-1"
              />
            </div>

            <div>
              <label
                htmlFor="hitl-notes"
                className="text-[11px] font-medium uppercase tracking-[0.12em] text-muted-foreground"
              >
                Notes (optional)
              </label>
              <textarea
                id="hitl-notes"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Analyst sign-off notes for the audit trail…"
                rows={2}
                disabled={resumeMutation.isPending}
                className="mt-2 w-full rounded-lg border border-border/60 bg-background px-3 py-2 text-sm outline-none ring-accent focus:ring-1"
              />
            </div>

            {isOverride && draftAction && (
              <p
                data-testid="hitl-override-warning"
                className="flex items-start gap-2 rounded-lg border border-warning/30 bg-warning/10 px-3 py-2 text-sm"
              >
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warning" />
                <span>
                  The agents proposed <strong>{draftAction.toUpperCase()}</strong>
                  {draftConvictionPct !== null && ` at ${draftConvictionPct}%`}. You are submitting{" "}
                  <strong>{action.toUpperCase()}</strong> at {convictionPct}%. This is recorded as
                  an override, not an approval.
                </span>
              </p>
            )}

            {error && <p className="text-sm text-destructive">{error}</p>}

            <Button
              type="submit"
              data-testid="hitl-resume-button"
              disabled={resumeMutation.isPending}
              className="gap-2"
            >
              {resumeMutation.isPending ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <UserCheck className="h-4 w-4" />
              )}
              {isOverride ? "Override & resume" : "Approve & resume"}
            </Button>
          </form>
        </div>
      )}
    </Panel>
  );
}

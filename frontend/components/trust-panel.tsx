"use client";

import { FileSearch } from "lucide-react";

import { evidenceCoverage, evidenceRefLabel } from "@/lib/claims";
import { evidenceQualityLabel, parseEvidenceBand } from "@/lib/conviction";
import type { Claim, Contradiction } from "@/lib/types";
import { cn } from "@/lib/utils";

interface TrustPanelProps {
  claims: Claim[];
  selectedId?: string | null;
  onClaimSelect?: (claim: Claim) => void;
  credibilityScores?: Record<string, number>;
  confidenceBand?: string | null;
  contradictions?: Contradiction[];
  className?: string;
}

function stanceColor(stance: string): string {
  if (stance === "bullish") return "text-bull";
  if (stance === "bearish") return "text-bear";
  return "text-muted-foreground";
}

function credibilityLabel(score: number): string {
  if (score >= 0.8) return "High";
  if (score >= 0.6) return "Medium";
  if (score >= 0.4) return "Low";
  return "Very Low";
}

function credibilityColor(score: number): string {
  if (score >= 0.8) return "bg-success/15 text-success ring-success/30";
  if (score >= 0.6) return "bg-accent/10 text-accent ring-accent/25";
  if (score >= 0.4) return "bg-warning/10 text-warning ring-warning/25";
  return "bg-destructive/10 text-destructive ring-destructive/25";
}

function averageCredibility(claim: Claim, scores: Record<string, number>): number | null {
  const values = claim.evidence_ids
    .map((id) => scores[id])
    .filter((value): value is number => typeof value === "number");
  if (!values.length) return null;
  return values.reduce((sum, value) => sum + value, 0) / values.length;
}

function bandBadgeClass(band: string): string {
  if (band === "high") return "bg-success/15 text-success ring-success/30";
  if (band === "medium") return "bg-warning/15 text-warning ring-warning/30";
  return "bg-destructive/15 text-destructive ring-destructive/30";
}

export function TrustPanel({
  claims,
  selectedId = null,
  onClaimSelect,
  credibilityScores = {},
  confidenceBand,
  contradictions = [],
  className,
}: TrustPanelProps) {
  const selected = claims.find((c) => c.id === selectedId);
  const coverage = evidenceCoverage(claims);
  const band = parseEvidenceBand(confidenceBand);

  return (
    <aside
      className={cn(
        "flex flex-col overflow-hidden rounded-xl border border-border/60 bg-surface shadow-panel",
        className,
      )}
    >
      <div className="border-b border-border/60 px-5 py-4">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="font-display text-lg font-medium">Trust & provenance</h2>
          {band && (
            <span
              data-testid="trust-confidence-band"
              className={cn(
                "rounded-full px-2 py-0.5 text-[10px] font-medium uppercase tracking-wide ring-1",
                bandBadgeClass(band),
              )}
            >
              {evidenceQualityLabel(band)}
            </span>
          )}
        </div>
        <p className="mt-0.5 text-sm text-muted-foreground" data-testid="trust-evidence-coverage">
          {claims.length === 0 ? (
            "Credibility scored from source authority"
          ) : (
            <>
              Claims citing evidence:{" "}
              <span
                className={cn(
                  "font-medium tabular-nums",
                  coverage.cited < coverage.total ? "text-bear" : "text-foreground",
                )}
              >
                {coverage.cited}/{coverage.total}
              </span>
              {coverage.fallback > 0 && (
                <span data-testid="trust-fallback-count">
                  {" "}
                  · {coverage.fallback} with a fallback ref
                </span>
              )}{" "}
              — credibility scored from source authority
            </>
          )}
        </p>
      </div>

      {contradictions.length > 0 && (
        <div className="border-b border-border/60 bg-background/30 px-5 py-3">
          <p className="text-[11px] font-medium uppercase tracking-[0.12em] text-muted-foreground">
            Contradictions ({contradictions.length})
          </p>
          <ul className="mt-2 space-y-2">
            {contradictions.slice(0, 3).map((row) => (
              <li
                key={`${row.topic}-${row.severity}`}
                data-testid="trust-contradiction-item"
                className="rounded-lg border border-border/50 bg-surface-raised/50 px-3 py-2 text-xs"
              >
                <span className="font-medium text-foreground">{row.topic}</span>
                <span className="ml-2 uppercase text-muted-foreground">· {row.severity}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      <ul className="max-h-96 flex-1 divide-y divide-border/40 overflow-y-auto">
        {claims.length === 0 ? (
          <li className="px-5 py-10 text-center text-sm text-muted-foreground">
            Claims appear as analysts complete their steps.
          </li>
        ) : (
          claims.map((claim) => {
            const avg = averageCredibility(claim, credibilityScores);
            return (
              <li key={claim.id}>
                <button
                  type="button"
                  data-testid="trust-claim-item"
                  onClick={() => onClaimSelect?.(claim)}
                  className={cn(
                    "w-full px-5 py-4 text-left transition-colors hover:bg-surface-raised/80",
                    selectedId === claim.id && "bg-accent/5 ring-1 ring-inset ring-accent/20",
                  )}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[11px] font-medium uppercase tracking-[0.12em] text-accent">
                      {claim.agent.replace(/_/g, " ")}
                    </span>
                    <div className="flex items-center gap-2">
                      {avg != null && (
                        <span
                          data-testid="trust-credibility-badge"
                          className={cn(
                            "rounded-full px-2 py-0.5 text-[10px] font-medium ring-1",
                            credibilityColor(avg),
                          )}
                        >
                          {credibilityLabel(avg)}
                        </span>
                      )}
                      <span
                        className={cn("text-xs font-medium capitalize", stanceColor(claim.stance))}
                      >
                        {claim.stance}
                      </span>
                    </div>
                  </div>
                  <p className="mt-2 text-sm leading-snug text-foreground">{claim.text}</p>
                  <p className="mt-2 font-mono text-[11px] text-muted-foreground">
                    <span
                      data-testid="trust-claim-refs"
                      className={cn(claim.evidence_fallback && "text-amber-500")}
                      title={
                        claim.evidence_fallback
                          ? "The model cited no valid evidence; Quorum attached the run's first evidence item as a placeholder."
                          : undefined
                      }
                    >
                      {evidenceRefLabel(claim)}
                    </span>{" "}
                    · {Math.round(claim.confidence * 100)}% conf.
                  </p>
                </button>
              </li>
            );
          })
        )}
      </ul>

      {selected && !onClaimSelect && (
        <div className="border-t border-border/60 bg-background/40 px-5 py-4">
          <p className="text-[11px] font-medium uppercase tracking-[0.12em] text-muted-foreground">
            Evidence preview
          </p>
          <div className="mt-3 flex items-start gap-3 rounded-lg border border-dashed border-border/60 bg-surface p-3">
            <FileSearch className="mt-0.5 h-4 w-4 shrink-0 text-accent" />
            <div className="min-w-0">
              <p className="text-xs text-muted-foreground">
                Source span highlight ships in the provenance drawer.
              </p>
              <ul className="mt-2 space-y-1">
                {selected.evidence_ids.map((id) => (
                  <li key={id} className="truncate font-mono text-[11px] text-accent/90">
                    {id}
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </div>
      )}
    </aside>
  );
}

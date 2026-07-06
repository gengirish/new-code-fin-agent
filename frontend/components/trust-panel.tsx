"use client";

import { FileSearch } from "lucide-react";

import type { Claim } from "@/lib/types";
import { cn } from "@/lib/utils";

interface TrustPanelProps {
  claims: Claim[];
  selectedId?: string | null;
  onClaimSelect?: (claim: Claim) => void;
  className?: string;
}

function stanceColor(stance: string): string {
  if (stance === "bullish") return "text-bull";
  if (stance === "bearish") return "text-bear";
  return "text-muted-foreground";
}

export function TrustPanel({
  claims,
  selectedId = null,
  onClaimSelect,
  className,
}: TrustPanelProps) {
  const selected = claims.find((c) => c.id === selectedId);

  return (
    <aside
      className={cn(
        "flex flex-col overflow-hidden rounded-xl border border-border/60 bg-surface shadow-panel",
        className,
      )}
    >
      <div className="border-b border-border/60 px-5 py-4">
        <h2 className="font-display text-lg font-medium">Trust & provenance</h2>
        <p className="mt-0.5 text-sm text-muted-foreground">
          Every claim cites evidence — click to inspect refs
        </p>
      </div>

      <ul className="max-h-96 flex-1 divide-y divide-border/40 overflow-y-auto">
        {claims.length === 0 ? (
          <li className="px-5 py-10 text-center text-sm text-muted-foreground">
            Claims appear as analysts complete their steps.
          </li>
        ) : (
          claims.map((claim) => (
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
                  <span className={cn("text-xs font-medium capitalize", stanceColor(claim.stance))}>
                    {claim.stance}
                  </span>
                </div>
                <p className="mt-2 text-sm leading-snug text-foreground">{claim.text}</p>
                <p className="mt-2 font-mono text-[11px] text-muted-foreground">
                  {claim.evidence_ids.length} evidence ref
                  {claim.evidence_ids.length === 1 ? "" : "s"} ·{" "}
                  {Math.round(claim.confidence * 100)}% conf.
                </p>
              </button>
            </li>
          ))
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

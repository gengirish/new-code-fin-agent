"use client";

import { FileText } from "lucide-react";
import { useState } from "react";

import type { Claim } from "@/lib/types";
import { cn } from "@/lib/utils";

interface TrustPanelProps {
  claims: Claim[];
  className?: string;
}

export function TrustPanel({ claims, className }: TrustPanelProps) {
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const selected = claims.find((c) => c.id === selectedId);

  return (
    <aside
      className={cn(
        "flex flex-col rounded-lg border border-border bg-surface",
        className,
      )}
    >
      <div className="border-b border-border px-4 py-3">
        <h2 className="text-sm font-medium">Trust & provenance</h2>
        <p className="mt-0.5 text-xs text-muted-foreground">
          Click a claim to inspect evidence refs
        </p>
      </div>

      <ul className="max-h-80 flex-1 overflow-y-auto divide-y divide-border">
        {claims.length === 0 ? (
          <li className="px-4 py-6 text-center text-sm text-muted-foreground">
            Claims appear as analysts complete their steps.
          </li>
        ) : (
          claims.map((claim) => (
            <li key={claim.id}>
              <button
                type="button"
                onClick={() => setSelectedId(claim.id)}
                className={cn(
                  "w-full px-4 py-3 text-left transition-colors hover:bg-border/40",
                  selectedId === claim.id && "bg-border/60",
                )}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-medium uppercase tracking-wide text-accent">
                    {claim.agent}
                  </span>
                  <span className="text-xs text-muted-foreground">
                    {Math.round(claim.confidence * 100)}%
                  </span>
                </div>
                <p className="mt-1 text-sm leading-snug text-foreground">{claim.text}</p>
                <p className="mt-1 text-xs text-muted-foreground">
                  {claim.evidence_ids.length} evidence ref
                  {claim.evidence_ids.length === 1 ? "" : "s"}
                </p>
              </button>
            </li>
          ))
        )}
      </ul>

      {selected && (
        <div className="border-t border-border px-4 py-3">
          <p className="text-xs font-medium text-muted-foreground">Evidence preview</p>
          <div className="mt-2 flex items-start gap-2 rounded-md border border-dashed border-border bg-background p-3">
            <FileText className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground" />
            <div className="min-w-0">
              <p className="text-xs text-muted-foreground">
                Source span highlight — coming in Phase 2 provenance drawer
              </p>
              <ul className="mt-2 space-y-1">
                {selected.evidence_ids.map((id) => (
                  <li key={id} className="truncate font-mono text-xs text-accent">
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

"use client";

import { useQuery } from "@tanstack/react-query";
import { AlertCircle, FileText, Loader2, X } from "lucide-react";
import { useEffect, useMemo } from "react";

import { getEvidenceByIds, getEvidenceForTicker } from "@/lib/api";
import type { Claim, EvidenceItem } from "@/lib/types";
import { cn } from "@/lib/utils";

interface ProvenanceDrawerProps {
  claim: Claim | null;
  open: boolean;
  onClose: () => void;
  ticker?: string;
  credibilityScores?: Record<string, number>;
}

function formatSourceType(sourceType: string): string {
  return sourceType.replace(/_/g, " ");
}

function highlightContent(content: string, span: string | null) {
  if (!span) {
    return content;
  }
  const idx = content.indexOf(span);
  if (idx === -1) {
    return (
      <>
        {content}{" "}
        <mark className="rounded bg-accent/20 px-0.5 text-foreground">{span}</mark>
      </>
    );
  }
  return (
    <>
      {content.slice(0, idx)}
      <mark className="rounded bg-accent/20 px-0.5 text-foreground">{span}</mark>
      {content.slice(idx + span.length)}
    </>
  );
}

function EvidenceCard({
  item,
  credibilityScore,
}: {
  item: EvidenceItem;
  credibilityScore?: number | null;
}) {
  return (
    <div
      className="rounded-lg border border-border/60 bg-background/40 p-4"
      data-testid="provenance-evidence-card"
      data-source-type={item.source_type}
    >
      <div className="flex flex-wrap items-center gap-2">
        <FileText className="h-4 w-4 text-accent" />
        <span
          className="text-xs font-medium uppercase tracking-wide text-muted-foreground"
          data-testid="provenance-source-type"
        >
          {formatSourceType(item.source_type)}
        </span>
        {item.stub && (
          <span
            data-testid="provenance-stub-badge"
            className="rounded-full bg-warning/15 px-2 py-0.5 text-[10px] font-medium uppercase tracking-wide text-warning ring-1 ring-warning/30"
          >
            Stub
          </span>
        )}
        {(credibilityScore ?? item.credibility_score) != null && (
          <span
            data-testid="provenance-credibility-badge"
            className="rounded-full bg-accent/10 px-2 py-0.5 text-[10px] font-medium text-accent ring-1 ring-accent/25"
          >
            Credibility {Math.round((credibilityScore ?? item.credibility_score ?? 0) * 100)}%
          </span>
        )}
      </div>
      <p className="mt-2 truncate font-mono text-[11px] text-accent/90">{item.source_ref}</p>
      <div className="mt-3 rounded border border-dashed border-accent/30 bg-accent/5 p-3">
        <p className="text-[10px] font-medium uppercase tracking-[0.12em] text-muted-foreground">
          Source span
        </p>
        <p className="mt-2 text-sm leading-relaxed text-foreground">
          {highlightContent(item.content, item.span)}
        </p>
      </div>
    </div>
  );
}

export function ProvenanceDrawer({
  claim,
  open,
  onClose,
  ticker,
  credibilityScores = {},
}: ProvenanceDrawerProps) {
  const evidenceIds = claim?.evidence_ids ?? [];

  const batchQuery = useQuery({
    queryKey: ["evidence-batch", evidenceIds],
    queryFn: () => getEvidenceByIds(evidenceIds),
    enabled: open && evidenceIds.length > 0,
  });

  const missingIds = useMemo(() => {
    if (!batchQuery.data) return evidenceIds;
    const found = new Set(batchQuery.data.map((row) => row.id));
    return evidenceIds.filter((id) => !found.has(id));
  }, [batchQuery.data, evidenceIds]);

  const tickerQuery = useQuery({
    queryKey: ["evidence-ticker", ticker, missingIds],
    queryFn: () => getEvidenceForTicker(ticker!),
    enabled: open && !!ticker && missingIds.length > 0 && batchQuery.isSuccess,
    select: (rows) => rows.filter((row) => missingIds.includes(row.id)),
  });

  const evidenceById = useMemo(() => {
    const map = new Map<string, EvidenceItem>();
    for (const row of batchQuery.data ?? []) {
      map.set(row.id, row);
    }
    for (const row of tickerQuery.data ?? []) {
      map.set(row.id, row);
    }
    return map;
  }, [batchQuery.data, tickerQuery.data]);

  useEffect(() => {
    if (!open) return;
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
    }
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open || !claim) return null;

  const isLoading = batchQuery.isLoading || (tickerQuery.isLoading && missingIds.length > 0);
  const isError = batchQuery.isError && (!ticker || tickerQuery.isError);

  return (
    <>
      <button
        type="button"
        aria-label="Close provenance panel"
        className="fixed inset-0 z-50 bg-background/60 backdrop-blur-sm"
        onClick={onClose}
      />
      <aside
        data-testid="provenance-drawer"
        className={cn(
          "fixed inset-y-0 right-0 z-50 flex w-full max-w-md flex-col border-l border-border/60 bg-surface shadow-panel",
          "animate-in",
        )}
      >
        <div className="flex items-start justify-between gap-4 border-b border-border/60 px-5 py-4">
          <div>
            <p className="text-[11px] font-medium uppercase tracking-[0.14em] text-accent">
              {claim.agent.replace(/_/g, " ")}
            </p>
            <h2 className="mt-1 font-display text-lg font-medium">Evidence provenance</h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-2 text-muted-foreground transition-colors hover:bg-surface-raised hover:text-foreground"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-5">
          <p className="text-sm leading-relaxed text-foreground">{claim.text}</p>

          {claim.evidence_fallback && claim.evidence_ids.length > 0 && (
            <p
              data-testid="provenance-fallback-note"
              className="mt-4 rounded-lg border border-amber-500/30 bg-amber-500/5 p-3 text-xs text-amber-600 dark:text-amber-400"
            >
              Fallback reference: the model cited no valid evidence for this claim, so Quorum
              attached the run&apos;s first evidence item. Treat it as a placeholder, not a citation.
            </p>
          )}

          <div className="mt-6 space-y-4">
            {claim.evidence_ids.length === 0 ? (
              <p className="text-sm text-muted-foreground">No evidence references linked.</p>
            ) : isLoading ? (
              <div className="flex items-center gap-2 text-sm text-muted-foreground">
                <Loader2 className="h-4 w-4 animate-spin" />
                Loading evidence…
              </div>
            ) : isError ? (
              <div className="flex items-start gap-2 rounded-lg border border-destructive/30 bg-destructive/5 p-3 text-sm text-destructive">
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
                <p>
                  {batchQuery.error instanceof Error
                    ? batchQuery.error.message
                    : "Could not load evidence spans."}
                </p>
              </div>
            ) : (
              claim.evidence_ids.map((id) => {
                const item = evidenceById.get(id);
                if (item) {
                  return (
                    <EvidenceCard
                      key={id}
                      item={item}
                      credibilityScore={credibilityScores[id]}
                    />
                  );
                }
                return (
                  <div
                    key={id}
                    className="rounded-lg border border-border/60 bg-background/40 p-4"
                  >
                    <div className="flex items-center gap-2">
                      <FileText className="h-4 w-4 text-muted-foreground" />
                      <span className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
                        Unknown source
                      </span>
                    </div>
                    <p className="mt-2 truncate font-mono text-[11px] text-muted-foreground">
                      {id}
                    </p>
                    <p className="mt-2 text-sm text-muted-foreground">
                      Evidence record not found for this organization.
                    </p>
                  </div>
                );
              })
            )}
          </div>
        </div>
      </aside>
    </>
  );
}

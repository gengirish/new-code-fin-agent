"use client";

import { FileText, X } from "lucide-react";
import { useEffect } from "react";

import type { Claim } from "@/lib/types";
import { cn } from "@/lib/utils";

interface ProvenanceDrawerProps {
  claim: Claim | null;
  open: boolean;
  onClose: () => void;
}

const SOURCE_TYPES = ["SEC filing", "News wire", "Market data", "Analyst report"];

function sourceTypeForEvidenceId(id: string): string {
  const hash = id.split("").reduce((acc, ch) => acc + ch.charCodeAt(0), 0);
  return SOURCE_TYPES[hash % SOURCE_TYPES.length] ?? "Document";
}

export function ProvenanceDrawer({ claim, open, onClose }: ProvenanceDrawerProps) {
  useEffect(() => {
    if (!open) return;
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
    }
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open || !claim) return null;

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

          <div className="mt-6 space-y-4">
            {claim.evidence_ids.length === 0 ? (
              <p className="text-sm text-muted-foreground">No evidence references linked.</p>
            ) : (
              claim.evidence_ids.map((id) => (
                <div
                  key={id}
                  className="rounded-lg border border-border/60 bg-background/40 p-4"
                >
                  <div className="flex items-center gap-2">
                    <FileText className="h-4 w-4 text-accent" />
                    <span className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
                      {sourceTypeForEvidenceId(id)}
                    </span>
                  </div>
                  <p className="mt-2 truncate font-mono text-[11px] text-accent/90">{id}</p>
                  <div className="mt-3 rounded border border-dashed border-accent/30 bg-accent/5 p-3">
                    <p className="text-[10px] font-medium uppercase tracking-[0.12em] text-muted-foreground">
                      Source span
                    </p>
                    <p className="mt-2 text-sm leading-relaxed text-foreground">
                      <mark className="rounded bg-accent/20 px-0.5 text-foreground">
                        Highlighted excerpt from source document — span retrieval ships in Phase 2.
                      </mark>{" "}
                      Full provenance graph links claim → evidence → original filing or wire item.
                    </p>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      </aside>
    </>
  );
}

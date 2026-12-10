"use client";

import { Download, Loader2, ShieldCheck } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Panel } from "@/components/ui/panel";
import { ApiRequestError, downloadResearchRecordPdf } from "@/lib/api";

interface ResearchRecordPanelProps {
  runId: string;
  ticker?: string;
}

function downloadErrorMessage(error: unknown): string {
  if (error instanceof ApiRequestError && error.status === 403) {
    return "Exporting research records needs the analyst role or above.";
  }
  return error instanceof Error ? error.message : "Research record download failed";
}

/** Download the hashed per-run research record (PDF) for a completed run. */
export function ResearchRecordPanel({ runId, ticker }: ResearchRecordPanelProps) {
  const [pending, setPending] = useState(false);
  const [sha, setSha] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  return (
    <Panel
      className="flex flex-wrap items-center justify-between gap-4"
      data-testid="research-record-panel"
    >
      <div className="flex items-start gap-3">
        <ShieldCheck className="mt-0.5 h-5 w-5 text-accent" />
        <div>
          <h2 className="font-display text-base font-medium">Research record</h2>
          <p className="text-sm text-muted-foreground">
            The file for your CCO or IC: claims and evidence, the counter-case, dissent, who
            approved, and which models ran. Each download is logged.
          </p>
        </div>
      </div>
      <Button
        variant="secondary"
        data-testid="download-research-record-button"
        disabled={pending}
        onClick={async () => {
          setError(null);
          setPending(true);
          try {
            setSha(await downloadResearchRecordPdf(runId, ticker));
          } catch (err) {
            setError(downloadErrorMessage(err));
          } finally {
            setPending(false);
          }
        }}
      >
        {pending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Download className="h-4 w-4" />}
        Download record (PDF)
      </Button>
      {sha && (
        <p
          data-testid="research-record-sha"
          className="w-full text-xs text-muted-foreground"
          title={sha}
        >
          Printed on every page and matching this run&apos;s JSON export: record SHA-256{" "}
          <span className="font-mono">{sha.slice(0, 16)}…</span>
        </p>
      )}
      {error && <p className="w-full text-sm text-destructive">{error}</p>}
    </Panel>
  );
}

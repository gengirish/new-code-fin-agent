import { AlertTriangle } from "lucide-react";

import type { RunDataQuality } from "@/lib/types";

interface StubModeBannerProps {
  mode: "stub" | "degraded";
  dataQuality?: RunDataQuality;
}

function stubbedSources(dataQuality?: RunDataQuality): string[] {
  return Object.entries(dataQuality?.sources ?? {})
    .filter(([, entry]) => entry.stub)
    .map(([name, entry]) =>
      entry.reasons.length ? `${name} (${entry.reasons.join(", ")})` : name,
    );
}

function unreachableSources(dataQuality?: RunDataQuality): string[] {
  return Object.entries(dataQuality?.declined_sources ?? {})
    .filter(([, entry]) => entry.reason === "unavailable")
    .map(([name]) => name);
}

export function StubModeBanner({ mode, dataQuality }: StubModeBannerProps) {
  const degraded = mode === "degraded";
  const sources = stubbedSources(dataQuality);
  const unreachable = unreachableSources(dataQuality);
  const degradedCopy =
    unreachable.length > 0 && sources.length === 0
      ? "Some sources were unreachable, so the analysis ran without their evidence."
      : "Some sources failed, so labeled synthetic evidence was used in their place. Claims citing it are not backed by real data.";
  return (
    <div
      data-testid={degraded ? "degraded-data-banner" : "stub-mode-banner"}
      role="status"
      className="flex items-start gap-3 rounded-xl border border-warning/30 bg-warning/8 px-5 py-4 shadow-panel"
    >
      <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-warning/15">
        <AlertTriangle className="h-4 w-4 text-warning" aria-hidden />
      </div>
      <div>
        <p className="text-sm font-medium text-warning">
          {degraded ? "Degraded data" : "Stub mode active"}
        </p>
        <p className="mt-1 text-sm leading-relaxed text-warning/80">
          {degraded
            ? degradedCopy
            : "Stub LLM or stub ingestion is on — outputs are deterministic placeholders, not real conviction."}{" "}
          Never ship {degraded ? "degraded" : "stub"} theses to clients or IC without review.
        </p>
        {degraded && sources.length > 0 && (
          <p
            data-testid="degraded-data-sources"
            className="mt-2 text-xs font-medium text-warning/80"
          >
            Stubbed sources: {sources.join("; ")}
          </p>
        )}
        {degraded && unreachable.length > 0 && (
          <p
            data-testid="degraded-unreachable-sources"
            className="mt-2 text-xs font-medium text-warning/80"
          >
            Unreachable sources: {unreachable.join(", ")}
          </p>
        )}
      </div>
    </div>
  );
}

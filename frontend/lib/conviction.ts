/**
 * Conviction and evidence-quality labels from one place (QA D14).
 *
 * Two different scales used to sit side by side and read as contradictions
 * ("68% Moderate" next to "Low confidence band"; "0%" next to "Medium
 * confidence band" while the decision was still pending):
 *
 * - conviction: the portfolio manager's 0–1 conviction in the decision;
 * - evidence quality: the trust node's band from source credibility minus
 *   contradiction penalties. It describes the evidence, not the decision.
 *
 * While the decision is pending (no conviction yet) neither is shown.
 */

export type EvidenceBand = "high" | "medium" | "low";

export type ConvictionDisplay =
  | { pending: true; percent: "—"; label: string; evidence: null }
  | {
      pending: false;
      percent: string;
      fraction: number;
      label: string;
      evidence: { band: EvidenceBand; label: string } | null;
    };

const PENDING_LABEL = "Awaiting portfolio manager decision…";

export function convictionLabel(conviction: number): string {
  if (conviction >= 0.75) return "High conviction";
  if (conviction >= 0.5) return "Moderate conviction";
  if (conviction >= 0.25) return "Low conviction";
  return "Uncertain";
}

export function parseEvidenceBand(band: string | null | undefined): EvidenceBand | null {
  const value = band?.trim().toLowerCase();
  return value === "high" || value === "medium" || value === "low" ? value : null;
}

export function evidenceQualityLabel(band: EvidenceBand): string {
  return `${band[0]!.toUpperCase()}${band.slice(1)} evidence quality`;
}

export function convictionDisplay(
  conviction: number | null | undefined,
  band: string | null | undefined,
): ConvictionDisplay {
  if (conviction == null || !Number.isFinite(conviction)) {
    return { pending: true, percent: "—", label: PENDING_LABEL, evidence: null };
  }
  const fraction = Math.min(1, Math.max(0, conviction));
  const evidenceBand = parseEvidenceBand(band);
  return {
    pending: false,
    percent: `${Math.round(fraction * 100)}%`,
    fraction,
    label: convictionLabel(fraction),
    evidence: evidenceBand
      ? { band: evidenceBand, label: evidenceQualityLabel(evidenceBand) }
      : null,
  };
}

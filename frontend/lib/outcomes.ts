/**
 * Display helpers for decision outcomes. Mirrors quorum/domain/outcome_scoring.py:
 * an UNSCORED outcome (missing or stub data) is neither a hit nor a miss.
 */

export const HORIZON_ORDER = ["1w", "1m", "3m"] as const;

type Result = "correct" | "miss" | "unscored";
type Reason = "no_benchmark_data" | "no_return_data" | "stub_data";

export function horizonRank(horizon: string): number {
  const index = (HORIZON_ORDER as readonly string[]).indexOf(horizon);
  return index === -1 ? HORIZON_ORDER.length : index;
}

/** Duration order (1w < 1m < 3m); unknown horizons last, alphabetically. */
export function sortByHorizon<T extends { horizon: string }>(items: readonly T[]): T[] {
  return [...items].sort(
    (a, b) => horizonRank(a.horizon) - horizonRank(b.horizon) || a.horizon.localeCompare(b.horizon),
  );
}

/** "+10.0%" style, or "—" when the value is missing or not finite. */
export function formatReturn(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return "—";
  return `${(value * 100).toFixed(1)}%`;
}

/** Whole-percent rate, or "—" when nothing has been scored. */
export function formatRate(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return "—";
  return `${Math.round(value * 100)}%`;
}

const UNSCORED_LABELS: Record<Reason, string> = {
  no_benchmark_data: "No benchmark data",
  no_return_data: "No return data",
  stub_data: "Stub data",
};

export function outcomeLabel(result: Result, reason?: Reason | null): string {
  if (result === "correct") return "Correct";
  if (result === "miss") return "Miss";
  return UNSCORED_LABELS[reason ?? "no_benchmark_data"];
}

export function outcomeTone(result: Result): "success" | "destructive" | "muted" {
  if (result === "correct") return "success";
  if (result === "miss") return "destructive";
  return "muted";
}

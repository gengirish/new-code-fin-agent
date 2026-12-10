/**
 * Claim list hygiene (QA D2, D3).
 *
 * The API dedupes claims, but an older API (or a refetch racing a stream) can
 * still hand the client the same claim twice. Dedupe by id, then by the same
 * natural key the backend uses: agent + stance + text, case and whitespace ignored.
 */

type ClaimLike = {
  id: string;
  agent: string;
  text: string;
  stance: string;
  evidence_ids: string[];
  /** The ref was attached by the backend sanitizer, not cited by the model. */
  evidence_fallback?: boolean;
};

export function claimKey(claim: Pick<ClaimLike, "agent" | "text" | "stance">): string {
  const text = claim.text.split(/\s+/).filter(Boolean).join(" ").toLowerCase();
  return `${claim.agent.trim().toLowerCase()}|${claim.stance.trim().toLowerCase()}|${text}`;
}

export function uniqueClaims<T extends ClaimLike>(claims: readonly T[]): T[] {
  const ids = new Set<string>();
  const keys = new Set<string>();
  const result: T[] = [];
  for (const claim of claims) {
    const key = claimKey(claim);
    if (ids.has(claim.id) || keys.has(key)) continue;
    ids.add(claim.id);
    keys.add(key);
    result.push(claim);
  }
  return result;
}

export type EvidenceCoverage = {
  /** Claims whose refs the model actually cited. */
  cited: number;
  /** Claims whose only ref is a sanitizer placeholder. */
  fallback: number;
  /** Claims with no ref at all (runs written before the sanitizer). */
  none: number;
  total: number;
};

/**
 * Honest provenance coverage. A fallback ref is a real evidence row but not a
 * citation, so it does not count as "citing evidence".
 */
export function evidenceCoverage(
  claims: readonly Pick<ClaimLike, "evidence_ids" | "evidence_fallback">[],
): EvidenceCoverage {
  let cited = 0;
  let fallback = 0;
  let none = 0;
  for (const claim of claims) {
    if (claim.evidence_ids.length === 0) none += 1;
    else if (claim.evidence_fallback) fallback += 1;
    else cited += 1;
  }
  return { cited, fallback, none, total: claims.length };
}

/** "1 evidence ref", "2 evidence refs", "1 fallback ref". */
export function evidenceRefLabel(
  claim: Pick<ClaimLike, "evidence_ids" | "evidence_fallback">,
): string {
  const n = claim.evidence_ids.length;
  const kind = claim.evidence_fallback && n > 0 ? "fallback" : "evidence";
  return `${n} ${kind} ref${n === 1 ? "" : "s"}`;
}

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

/** Honest provenance coverage: how many claims link at least one evidence span. */
export function evidenceCoverage(claims: readonly Pick<ClaimLike, "evidence_ids">[]): {
  withEvidence: number;
  total: number;
} {
  const withEvidence = claims.filter((c) => c.evidence_ids.length > 0).length;
  return { withEvidence, total: claims.length };
}

/**
 * Journal thesis sections (QA D4).
 *
 * HITL decisions stored "Bull case: … Bear case: …" as one string, cut at 500
 * characters. The API now sends the full debate theses as bull_case / bear_case;
 * render them as two paragraphs and drop the cut composite.
 */

const COMPOSITE = /^\s*Bull case:\s*([\s\S]*?)\s*Bear case:\s*([\s\S]*)$/;

export type ThesisSections = {
  summary: string | null;
  bull: string | null;
  bear: string | null;
};

export function thesisSections(
  thesisSummary: string | null | undefined,
  bullCase?: string | null,
  bearCase?: string | null,
): ThesisSections {
  const summary = thesisSummary?.trim() || null;
  const composite = summary ? COMPOSITE.exec(summary) : null;
  if (composite) {
    return {
      summary: null,
      bull: bullCase?.trim() || composite[1].trim() || null,
      bear: bearCase?.trim() || composite[2].trim() || null,
    };
  }
  return { summary, bull: bullCase?.trim() || null, bear: bearCase?.trim() || null };
}

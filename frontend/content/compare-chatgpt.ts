/**
 * Captured side-by-side for the /compare/chatgpt page.
 *
 * Keep this null until a REAL capture exists: the page returns 404 while it is null.
 * Fill it only by following docs/COMPLIANCE_POSITIONING.md §3 (live-mode Quorum run plus an
 * unedited ChatGPT answer from the same day). Never put invented or "illustrative" output here.
 */

export interface CapturedClaim {
  agent: string;
  stance: "bullish" | "bearish" | "neutral";
  text: string;
  /** Verbatim span from the source document. */
  evidenceSpan: string;
  sourceLabel: string;
  sourceUrl: string;
}

export interface ComparisonCapture {
  ticker: string;
  /** ISO date both runs were made. */
  capturedOn: string;
  quorum: {
    /** Must be "live": stub-mode output is never published. */
    mode: "live";
    rating: string;
    conviction: number;
    dissent: string;
    claims: CapturedClaim[];
    debate: { bull: string; bear: string };
    journalEntry: string;
  };
  chatgpt: {
    model: string;
    prompt: string;
    /** Full unedited answer. */
    answer: string;
  };
}

export const CHATGPT_COMPARISON: ComparisonCapture | null = null;

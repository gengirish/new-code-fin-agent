/**
 * Ticker input validation (QA D16). Uppercase letters, digits and . - &,
 * 1–20 characters: covers AAPL, BRK.B, TATASTEEL.NS, M&M, BAJAJ-AUTO.
 */
import { z } from "zod";

export const TICKER_PATTERN = "^[A-Z0-9.\\-&]{1,20}$";
export const TICKER_MAX_LENGTH = 20;

export const TickerSchema = z
  .string()
  .trim()
  .toUpperCase()
  .min(1, "Enter a ticker symbol")
  .max(TICKER_MAX_LENGTH, `At most ${TICKER_MAX_LENGTH} characters`)
  .regex(new RegExp(TICKER_PATTERN), "Use letters, digits, '.', '-' or '&' only");

/** Uppercase as the user types; spaces are dropped. */
export function normalizeTickerInput(raw: string): string {
  return raw.toUpperCase().replace(/\s+/g, "");
}

export type TickerCheck = { ok: true; ticker: string } | { ok: false; message: string };

export function checkTicker(raw: string): TickerCheck {
  const result = TickerSchema.safeParse(raw);
  return result.success
    ? { ok: true, ticker: result.data }
    : { ok: false, message: result.error.issues[0]?.message ?? "Invalid ticker" };
}

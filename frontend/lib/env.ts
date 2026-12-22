/**
 * Env values are trimmed at read time (QA D11): a value pasted into Vercel
 * with a trailing CRLF produced the docs link "https://…fly.dev\r\n/api/docs".
 *
 * Pass the value, not its name: Next.js inlines NEXT_PUBLIC_* only where the
 * code says `process.env.NEXT_PUBLIC_X` literally.
 */

/** Trimmed value, or the fallback when unset or blank. */
export function envValue(raw: string | undefined, fallback: string): string;
export function envValue(raw: string | undefined): string | undefined;
export function envValue(raw: string | undefined, fallback?: string): string | undefined {
  const value = raw?.trim();
  return value ? value : fallback;
}

/** Trimmed URL without trailing slashes, so `${base}/api/...` never doubles one. */
export function envUrl(raw: string | undefined, fallback: string): string {
  return envValue(raw, fallback).replace(/\/+$/, "");
}

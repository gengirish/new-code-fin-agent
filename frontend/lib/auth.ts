/**
 * Auth headers for Quorum API requests.
 *
 * Priority:
 * 1. Clerk session token (when signed in via ClerkProvider)
 * 2. Dev bypass token (`NEXT_PUBLIC_DEV_AUTH_TOKEN`) for local E2E
 */
import { envValue } from "./env";

type TokenGetter = () => Promise<string | null>;

let clerkTokenGetter: TokenGetter | null = null;

export function setClerkTokenGetter(getter: TokenGetter | null): void {
  clerkTokenGetter = getter;
}

export function getDevAuthToken(): string | undefined {
  return envValue(process.env.NEXT_PUBLIC_DEV_AUTH_TOKEN);
}

export async function getAuthHeaders(): Promise<HeadersInit> {
  const headers: Record<string, string> = {
    Accept: "application/json",
  };

  if (clerkTokenGetter) {
    const token = await clerkTokenGetter();
    if (token) {
      headers.Authorization = `Bearer ${token}`;
      return headers;
    }
  }

  const devToken = getDevAuthToken();
  if (devToken) {
    headers.Authorization = `Bearer ${devToken}`;
  }

  return headers;
}

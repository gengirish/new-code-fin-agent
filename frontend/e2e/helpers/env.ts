/** Shared E2E environment helpers. */

export const DEPLOYED_FRONTEND_URL =
  process.env.PLAYWRIGHT_BASE_URL ?? "https://quorum-girish-hiremaths-projects.vercel.app";

export const DEPLOYED_API_URL =
  process.env.NEXT_PUBLIC_API_URL ?? "https://new-code-fin-api.fly.dev";

export function isDeployedTarget(): boolean {
  return process.env.E2E_TARGET === "deployed";
}

export function apiBaseUrl(): string {
  if (isDeployedTarget()) {
    return DEPLOYED_API_URL;
  }
  return process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
}

export function devAuthToken(): string {
  return process.env.E2E_DEV_AUTH_TOKEN ?? process.env.NEXT_PUBLIC_DEV_AUTH_TOKEN ?? "";
}

export function adminAuthToken(): string {
  return process.env.E2E_ADMIN_AUTH_TOKEN ?? "";
}

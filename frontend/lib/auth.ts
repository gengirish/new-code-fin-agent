/**
 * Dev auth bypass for local / staging UI.
 *
 * The API must have `APP_ENV=development` (enables dev_auth_bypass).
 * Set `NEXT_PUBLIC_DEV_AUTH_TOKEN` to a base64url-encoded JSON payload:
 *
 * ```json
 * {
 *   "sub": "<uuid>",
 *   "org_id": "<uuid>",
 *   "role": "analyst",
 *   "email": "dev@example.com"
 * }
 * ```
 *
 * Encode with: `Buffer.from(JSON.stringify(payload)).toString("base64url")`
 * Send as: `Authorization: Bearer <token>`
 */

export function getDevAuthToken(): string | undefined {
  return process.env.NEXT_PUBLIC_DEV_AUTH_TOKEN;
}

export function getAuthHeaders(): HeadersInit {
  const token = getDevAuthToken();
  const headers: Record<string, string> = {
    Accept: "application/json",
  };
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }
  return headers;
}

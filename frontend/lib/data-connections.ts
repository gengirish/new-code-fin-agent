import { apiFetch } from "@/lib/api";

export interface DataVendorField {
  name: string;
  label: string;
  secret: boolean;
}

export interface DataVendor {
  vendor: string;
  display_name: string;
  description: string;
  available: boolean;
  demo: boolean;
  fields: DataVendorField[];
}

/** A stored connection. Credentials are write-only: the API only returns masked hints. */
export interface DataConnection {
  id: string;
  vendor: string;
  display_name: string;
  status: string;
  hints: Record<string, string>;
  key_version: number;
  last_success_at: string | null;
  last_error: string | null;
  created_at: string;
  updated_at: string;
}

export interface DataConnectionTestResult {
  ok: boolean;
  status: string;
  error: string | null;
}

const BASE = "/api/v1/data-connections";

export function listDataVendors(): Promise<DataVendor[]> {
  return apiFetch(`${BASE}/vendors`);
}

export function listDataConnections(): Promise<DataConnection[]> {
  return apiFetch(BASE);
}

export function connectDataVendor(
  vendor: string,
  credentials: Record<string, string>,
): Promise<DataConnection> {
  return apiFetch(`${BASE}/${encodeURIComponent(vendor)}`, {
    method: "PUT",
    body: JSON.stringify({ credentials }),
  });
}

export function testDataConnection(vendor: string): Promise<DataConnectionTestResult> {
  return apiFetch(`${BASE}/${encodeURIComponent(vendor)}/test`, { method: "POST" });
}

export function disconnectDataVendor(vendor: string): Promise<void> {
  return apiFetch(`${BASE}/${encodeURIComponent(vendor)}`, { method: "DELETE" });
}

export const CONNECTION_ERROR_LABELS: Record<string, string> = {
  vendor_auth_failed: "The vendor rejected the stored credentials. Reconnect with a valid key.",
  vendor_unreachable: "Could not reach the vendor. Try again shortly.",
  vendor_rate_limited: "The vendor is rate limiting this account.",
  credential_unreadable: "The stored credential could not be read. Reconnect to fix it.",
  fetch_failed: "The last fetch failed.",
  vendor_not_connected: "No credentials were available for the last run.",
};

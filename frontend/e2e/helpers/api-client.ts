import type { APIRequestContext } from "@playwright/test";

import { adminAuthToken, apiBaseUrl, devAuthToken } from "./env";

export interface IngestionRunResponse {
  id: string;
  ticker_symbol: string;
  status: string;
  sources: string[];
  stats: {
    inserted?: { evidence?: number; social_posts?: number };
    sources?: Record<string, unknown>;
  };
}

export interface EvidenceItemResponse {
  id: string;
  source_type: string;
  source_ref: string;
  span: string | null;
  content: string;
}

export interface AnalysisRunResponse {
  id: string;
  ticker_symbol: string;
  status: string;
  mode: string;
}

export interface ReportResponse {
  id: string;
  analysis_run_id: string;
  format: string;
  download_url: string;
  email_status?: string | null;
}

export interface AuditLogEntryResponse {
  id: string;
  action: string;
  resource_type: string;
  resource_id: string | null;
  metadata: Record<string, unknown>;
  created_at: string;
}

function authHeaders(token?: string): Record<string, string> {
  const resolved = token ?? devAuthToken();
  if (!resolved) {
    throw new Error("E2E auth token is required for API client tests");
  }
  return {
    Authorization: `Bearer ${resolved}`,
    Accept: "application/json",
    "Content-Type": "application/json",
  };
}

export async function getHealth(request: APIRequestContext) {
  const response = await request.get(`${apiBaseUrl()}/api/v1/health`);
  return {
    ok: response.ok(),
    status: response.status(),
    body: (await response.json()) as { status?: string; db?: string; redis?: string },
  };
}

export async function createIngestionRun(
  request: APIRequestContext,
  ticker: string,
  sources: string[],
): Promise<{ runId: string; status: number }> {
  const response = await request.post(`${apiBaseUrl()}/api/v1/ingestion/runs`, {
    headers: authHeaders(),
    data: { ticker, sources },
  });
  const body = (await response.json()) as { run_id?: string; detail?: string };
  if (!response.ok() || !body.run_id) {
    throw new Error(
      `createIngestionRun failed (${response.status()}): ${body.detail ?? JSON.stringify(body)}`,
    );
  }
  return { runId: body.run_id, status: response.status() };
}

export async function getIngestionRun(
  request: APIRequestContext,
  runId: string,
): Promise<IngestionRunResponse> {
  const response = await request.get(`${apiBaseUrl()}/api/v1/ingestion/runs/${runId}`, {
    headers: authHeaders(),
  });
  if (!response.ok()) {
    throw new Error(`getIngestionRun failed (${response.status()})`);
  }
  return (await response.json()) as IngestionRunResponse;
}

export async function listIngestionEvidence(
  request: APIRequestContext,
  runId: string,
): Promise<EvidenceItemResponse[]> {
  const response = await request.get(`${apiBaseUrl()}/api/v1/ingestion/runs/${runId}/evidence`, {
    headers: authHeaders(),
  });
  if (!response.ok()) {
    throw new Error(`listIngestionEvidence failed (${response.status()})`);
  }
  return (await response.json()) as EvidenceItemResponse[];
}

/** Poll ingestion run until completed, partial, or failed. */
export async function waitForIngestionRun(
  request: APIRequestContext,
  runId: string,
  timeoutMs = 90_000,
): Promise<IngestionRunResponse> {
  const started = Date.now();
  while (Date.now() - started < timeoutMs) {
    const run = await getIngestionRun(request, runId);
    if (["completed", "partial", "failed"].includes(run.status)) {
      return run;
    }
    await new Promise((resolve) => setTimeout(resolve, 2_000));
  }
  throw new Error(`Ingestion run ${runId} did not finish within ${timeoutMs}ms`);
}

export async function createAnalysisRun(
  request: APIRequestContext,
  ticker: string,
): Promise<{ runId: string; status: number }> {
  const response = await request.post(`${apiBaseUrl()}/api/v1/analysis/runs`, {
    headers: authHeaders(),
    data: { ticker },
  });
  const body = (await response.json()) as { run_id?: string; detail?: string };
  if (!response.ok() || !body.run_id) {
    throw new Error(
      `createAnalysisRun failed (${response.status()}): ${body.detail ?? JSON.stringify(body)}`,
    );
  }
  return { runId: body.run_id, status: response.status() };
}

export async function getAnalysisRun(
  request: APIRequestContext,
  runId: string,
): Promise<AnalysisRunResponse> {
  const response = await request.get(`${apiBaseUrl()}/api/v1/analysis/runs/${runId}`, {
    headers: authHeaders(),
  });
  if (!response.ok()) {
    throw new Error(`getAnalysisRun failed (${response.status()})`);
  }
  return (await response.json()) as AnalysisRunResponse;
}

export async function waitForAnalysisRun(
  request: APIRequestContext,
  runId: string,
  timeoutMs = 120_000,
): Promise<AnalysisRunResponse> {
  const started = Date.now();
  while (Date.now() - started < timeoutMs) {
    const run = await getAnalysisRun(request, runId);
    if (["completed", "failed", "awaiting_review"].includes(run.status)) {
      return run;
    }
    await new Promise((resolve) => setTimeout(resolve, 2_000));
  }
  throw new Error(`Analysis run ${runId} did not finish within ${timeoutMs}ms`);
}

export async function generateReport(
  request: APIRequestContext,
  runId: string,
  options: { format?: "pdf" | "html" } = {},
): Promise<ReportResponse> {
  const response = await request.post(`${apiBaseUrl()}/api/v1/reports/${runId}`, {
    headers: authHeaders(),
    data: { format: options.format ?? "pdf" },
  });
  const body = (await response.json()) as ReportResponse & { detail?: string };
  if (!response.ok()) {
    throw new Error(
      `generateReport failed (${response.status()}): ${body.detail ?? JSON.stringify(body)}`,
    );
  }
  return body;
}

export async function sendReportEmail(
  request: APIRequestContext,
  reportId: string,
): Promise<{ status: string; email: string; provider?: string | null }> {
  const response = await request.post(`${apiBaseUrl()}/api/v1/reports/${reportId}/send`, {
    headers: authHeaders(),
    data: {},
  });
  const body = (await response.json()) as {
    status: string;
    email: string;
    provider?: string | null;
    detail?: string;
  };
  if (!response.ok()) {
    throw new Error(
      `sendReportEmail failed (${response.status()}): ${body.detail ?? JSON.stringify(body)}`,
    );
  }
  return body;
}

export async function downloadReport(
  request: APIRequestContext,
  reportId: string,
): Promise<{ status: number; contentType: string; body: Buffer }> {
  const response = await request.get(`${apiBaseUrl()}/api/v1/reports/${reportId}/download`, {
    headers: authHeaders(),
  });
  const contentType = response.headers()["content-type"] ?? "";
  const body = Buffer.from(await response.body());
  return { status: response.status(), contentType, body };
}

export async function getAuditLog(
  request: APIRequestContext,
  options: { limit?: number; token?: string } = {},
): Promise<AuditLogEntryResponse[]> {
  const token = options.token ?? adminAuthToken();
  if (!token) {
    throw new Error("E2E_ADMIN_AUTH_TOKEN is required for audit log API tests");
  }
  const limit = options.limit ?? 25;
  const response = await request.get(`${apiBaseUrl()}/api/v1/admin/audit-log?limit=${limit}`, {
    headers: authHeaders(token),
  });
  if (!response.ok()) {
    const body = (await response.json()) as { detail?: string };
    throw new Error(`getAuditLog failed (${response.status()}): ${body.detail ?? "unknown"}`);
  }
  return (await response.json()) as AuditLogEntryResponse[];
}

/** Fetch a generated report's raw bytes with the dev auth token. */
export async function downloadReportBytes(
  request: APIRequestContext,
  url: string,
  token?: string,
): Promise<Buffer> {
  const res = await request.get(url, {
    headers: { Authorization: `Bearer ${token ?? devAuthToken()}` },
  });
  if (!res.ok()) {
    throw new Error(`report download failed (${res.status()})`);
  }
  return res.body();
}

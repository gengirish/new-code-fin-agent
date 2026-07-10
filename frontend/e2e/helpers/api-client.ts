import type { APIRequestContext } from "@playwright/test";

import { apiBaseUrl, devAuthToken } from "./env";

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

function authHeaders(): Record<string, string> {
  const token = devAuthToken();
  if (!token) {
    throw new Error("E2E_DEV_AUTH_TOKEN is required for API client tests");
  }
  return {
    Authorization: `Bearer ${token}`,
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

import { getAuthHeaders } from "./auth";
import type {
  AnalysisRun,
  ApiError,
  Calibration,
  Claim,
  Decision,
} from "./types";

export class ApiRequestError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
    this.name = "ApiRequestError";
  }
}

export function getApiUrl(): string {
  return process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
}

async function parseError(res: Response): Promise<string> {
  try {
    const body = (await res.json()) as ApiError;
    if (typeof body.detail === "string") return body.detail;
  } catch {
    /* ignore */
  }
  return res.statusText || `HTTP ${res.status}`;
}

async function apiFetch<T>(
  path: string,
  init?: RequestInit,
): Promise<T> {
  const url = `${getApiUrl()}${path}`;
  const authHeaders = await getAuthHeaders();
  const res = await fetch(url, {
    ...init,
    headers: {
      ...authHeaders,
      ...(init?.body ? { "Content-Type": "application/json" } : {}),
      ...init?.headers,
    },
    cache: "no-store",
  });

  if (!res.ok) {
    throw new ApiRequestError(await parseError(res), res.status);
  }

  if (res.status === 204) {
    return undefined as T;
  }

  return res.json() as Promise<T>;
}

export async function getHealth(): Promise<{
  status: string;
  db: string;
  redis: string;
}> {
  return apiFetch("/api/v1/health");
}

export async function createAnalysisRun(ticker: string): Promise<{ run_id: string }> {
  return apiFetch("/api/v1/analysis/runs", {
    method: "POST",
    body: JSON.stringify({ ticker: ticker.toUpperCase().trim() }),
  });
}

export async function getAnalysisRun(runId: string): Promise<AnalysisRun> {
  return apiFetch(`/api/v1/analysis/runs/${runId}`);
}

export async function getAnalysisRunClaims(runId: string): Promise<Claim[]> {
  return apiFetch(`/api/v1/analysis/runs/${runId}/claims`);
}

export async function getJournalDecisions(): Promise<Decision[]> {
  try {
    const data = await apiFetch<{ items?: Decision[] } | Decision[]>(
      "/api/v1/journal/decisions",
    );
    return Array.isArray(data) ? data : (data.items ?? []);
  } catch (err) {
    if (err instanceof ApiRequestError && err.status === 404) {
      return [];
    }
    throw err;
  }
}

export async function getJournalCalibration(): Promise<Calibration | null> {
  try {
    return await apiFetch<Calibration>("/api/v1/journal/calibration");
  } catch (err) {
    if (err instanceof ApiRequestError && err.status === 404) {
      return null;
    }
    throw err;
  }
}

export function getAnalysisStreamUrl(runId: string): string {
  return `${getApiUrl()}/api/v1/analysis/runs/${runId}/stream`;
}

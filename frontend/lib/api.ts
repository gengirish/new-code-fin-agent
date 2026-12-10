import { getAuthHeaders } from "./auth";
import { uniqueClaims } from "./claims";
import {
  CalibrationSchema,
  DecisionDetailSchema,
  DecisionListResponseSchema,
  RunTimelineSchema,
} from "./schemas";
import type {
  Alert,
  AlertsListResult,
  AnalysisRun,
  AnalysisRunListResponse,
  ApiError,
  AuthMe,
  BillingUsage,
  Calibration,
  CheckoutResponse,
  Claim,
  DataDeletionResponse,
  AuditLogEntry,
  InterruptState,
  ResumeRunRequest,
  Decision,
  DecisionDetail,
  ResearchDocument,
  EvidenceItem,
  GenerateReportOptions,
  Report,
  RunEvent,
  SendReportResponse,
  Watchlist,
  WatchlistItem,
} from "./types";
import { envUrl } from "./env";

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
  return envUrl(process.env.NEXT_PUBLIC_API_URL, "http://localhost:8000");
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

export async function apiFetch<T>(
  path: string,
  init?: RequestInit,
): Promise<T> {
  const url = `${getApiUrl()}${path}`;
  const authHeaders = await getAuthHeaders();
  const res = await fetch(url, {
    ...init,
    headers: {
      ...authHeaders,
      // FormData sets its own multipart boundary header.
      ...(init?.body && !(init.body instanceof FormData)
        ? { "Content-Type": "application/json" }
        : {}),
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

function flattenDecision(detail: DecisionDetail): Decision {
  const { decision, outcomes, lesson } = detail;
  const primary = outcomes[0];
  return {
    id: decision.id,
    analysis_run_id: decision.analysis_run_id,
    ticker: decision.ticker,
    action: decision.action,
    conviction: decision.conviction,
    decided_at: decision.decided_at,
    thesis_summary: decision.thesis_summary,
    dissent_summary: decision.dissent_summary,
    shipped_to: decision.shipped_to ?? null,
    shipped_at: decision.shipped_at ?? null,
    finalization_source: decision.finalization_source ?? null,
    outcomes,
    lesson,
    outcome: primary
      ? {
          result: primary.result,
          unscored_reason: primary.unscored_reason,
          realized_return: primary.realized_return,
          horizon: primary.horizon,
        }
      : undefined,
  };
}

export async function getHealth(): Promise<{
  status: string;
  db: string;
  redis: string;
}> {
  return apiFetch("/api/v1/health");
}

export async function getAuthMe(): Promise<AuthMe> {
  return apiFetch<AuthMe>("/api/v1/auth/me");
}

type SyncAuthOrgResult = {
  user_id: string;
  org_id: string;
  org_name: string;
  role: string;
  clerk_org_id: string;
};

const syncInFlight = new Map<string, Promise<SyncAuthOrgResult>>();

/**
 * POST /auth/sync. Identical calls made while one is in flight share it (QA D8):
 * the provider bootstrap and Settings' 403 recovery used to sync in parallel.
 */
export async function syncAuthOrg(body?: {
  org_name?: string;
  org_slug?: string;
}): Promise<SyncAuthOrgResult> {
  const payload = JSON.stringify(body ?? {});
  const pending = syncInFlight.get(payload);
  if (pending) return pending;
  const request = apiFetch<SyncAuthOrgResult>("/api/v1/auth/sync", {
    method: "POST",
    body: payload,
  }).finally(() => syncInFlight.delete(payload));
  syncInFlight.set(payload, request);
  return request;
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

export async function listAnalysisRuns(params?: {
  limit?: number;
  offset?: number;
  includeFailed?: boolean;
}): Promise<AnalysisRunListResponse> {
  const search = new URLSearchParams();
  if (params?.limit != null) search.set("limit", String(params.limit));
  if (params?.offset != null) search.set("offset", String(params.offset));
  if (params?.includeFailed === false) search.set("include_failed", "false");
  const qs = search.toString();
  return apiFetch(`/api/v1/analysis/runs${qs ? `?${qs}` : ""}`);
}

export async function getAnalysisRunTimeline(runId: string): Promise<RunEvent[]> {
  const raw = await apiFetch<unknown>(`/api/v1/analysis/runs/${runId}/timeline`);
  return RunTimelineSchema.parse(raw) as RunEvent[];
}

export async function getAnalysisRunClaims(runId: string): Promise<Claim[]> {
  const claims = await apiFetch<Claim[]>(`/api/v1/analysis/runs/${runId}/claims`);
  return uniqueClaims(claims);
}

export async function getAnalysisRunInterrupt(runId: string): Promise<InterruptState> {
  return apiFetch(`/api/v1/analysis/runs/${runId}/interrupt`);
}

export async function retryAnalysisRun(runId: string): Promise<{ run_id: string }> {
  return apiFetch(`/api/v1/analysis/runs/${runId}/retry`, {
    method: "POST",
  });
}

export async function resumeAnalysisRun(
  runId: string,
  body: ResumeRunRequest,
): Promise<AnalysisRun> {
  return apiFetch(`/api/v1/analysis/runs/${runId}/resume`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function getEvidenceByIds(ids: string[]): Promise<EvidenceItem[]> {
  if (ids.length === 0) return [];
  return apiFetch<EvidenceItem[]>("/api/v1/ingestion/evidence/batch", {
    method: "POST",
    body: JSON.stringify({ ids }),
  });
}

export async function getEvidenceForTicker(ticker: string): Promise<EvidenceItem[]> {
  const symbol = ticker.toUpperCase().trim();
  return apiFetch<EvidenceItem[]>(
    `/api/v1/ingestion/evidence?ticker=${encodeURIComponent(symbol)}`,
  );
}

export async function getJournalDecisions(): Promise<Decision[]> {
  try {
    const raw = await apiFetch<unknown>("/api/v1/journal/decisions");
    return DecisionListResponseSchema.parse(raw).items.map(flattenDecision);
  } catch (err) {
    if (err instanceof ApiRequestError && err.status === 404) {
      return [];
    }
    throw err;
  }
}

export async function getDecisionDetail(decisionId: string): Promise<DecisionDetail> {
  return DecisionDetailSchema.parse(await apiFetch<unknown>(`/api/v1/journal/decisions/${decisionId}`));
}

export async function shipDecisionToIc(
  decisionId: string,
  destination: "ic" | "client" | "internal",
): Promise<DecisionDetail> {
  const raw = await apiFetch<unknown>(`/api/v1/journal/decisions/${decisionId}/ship`, {
    method: "POST",
    body: JSON.stringify({ destination }),
  });
  return DecisionDetailSchema.parse(raw);
}

export async function getJournalDecision(decisionId: string): Promise<Decision> {
  const detail = await getDecisionDetail(decisionId);
  return flattenDecision(detail);
}

export async function getJournalCalibration(): Promise<Calibration | null> {
  try {
    return CalibrationSchema.parse(await apiFetch<unknown>("/api/v1/journal/calibration"));
  } catch (err) {
    if (err instanceof ApiRequestError && err.status === 404) {
      return null;
    }
    throw err;
  }
}

export async function listWatchlists(): Promise<Watchlist[]> {
  return apiFetch("/api/v1/watchlists");
}

export async function createWatchlist(name: string): Promise<Watchlist> {
  return apiFetch("/api/v1/watchlists", {
    method: "POST",
    body: JSON.stringify({ name: name.trim() }),
  });
}

export async function deleteWatchlist(watchlistId: string): Promise<void> {
  await apiFetch(`/api/v1/watchlists/${watchlistId}`, { method: "DELETE" });
}

export async function listWatchlistItems(watchlistId: string): Promise<WatchlistItem[]> {
  return apiFetch(`/api/v1/watchlists/${watchlistId}/items`);
}

export async function addWatchlistTicker(
  watchlistId: string,
  ticker: string,
): Promise<WatchlistItem> {
  return apiFetch(`/api/v1/watchlists/${watchlistId}/items`, {
    method: "POST",
    body: JSON.stringify({ ticker: ticker.toUpperCase().trim() }),
  });
}

export async function removeWatchlistTicker(
  watchlistId: string,
  itemId: string,
): Promise<void> {
  await apiFetch(`/api/v1/watchlists/${watchlistId}/items/${itemId}`, {
    method: "DELETE",
  });
}

export async function generateReport(
  runId: string,
  options: GenerateReportOptions = {},
): Promise<Report> {
  return apiFetch(`/api/v1/reports/${runId}`, {
    method: "POST",
    body: JSON.stringify({
      format: options.format ?? "pdf",
      send_email: options.send_email ?? false,
      email: options.email ?? null,
    }),
  });
}

export async function sendReport(
  reportId: string,
  email?: string,
): Promise<SendReportResponse> {
  return apiFetch(`/api/v1/reports/${reportId}/send`, {
    method: "POST",
    body: JSON.stringify({ email: email ?? null }),
  });
}

export async function getReport(reportId: string): Promise<Report> {
  return apiFetch(`/api/v1/reports/${reportId}`);
}

function reportDownloadNeedsAuth(downloadUrl: string): boolean {
  return downloadUrl.startsWith("/api/") || downloadUrl.startsWith("stub://");
}

function resolveReportDownloadUrl(report: Report): string {
  const { download_url: downloadUrl, id: reportId } = report;
  if (downloadUrl.startsWith("stub://")) {
    return `${getApiUrl()}/api/v1/reports/${reportId}/download`;
  }
  if (downloadUrl.startsWith("http://") || downloadUrl.startsWith("https://")) {
    return downloadUrl;
  }
  return `${getApiUrl()}${downloadUrl}`;
}

/** Download report HTML — uses authenticated fetch when storage is stub (API path). */
export async function downloadReport(report: Report, ticker?: string): Promise<void> {
  const url = resolveReportDownloadUrl(report);

  if (!reportDownloadNeedsAuth(report.download_url)) {
    window.open(url, "_blank", "noopener,noreferrer");
    return;
  }

  const authHeaders = await getAuthHeaders();
  const res = await fetch(url, { headers: authHeaders, cache: "no-store" });
  if (!res.ok) {
    throw new ApiRequestError(await parseError(res), res.status);
  }

  saveBlob(
    await res.blob(),
    `quorum-report-${(ticker ?? report.analysis_run_id).toLowerCase()}.${
      report.format === "pdf" ? "pdf" : "html"
    }`,
  );
}

function saveBlob(blob: Blob, filename: string): void {
  const objectUrl = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = objectUrl;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  document.body.removeChild(anchor);
  URL.revokeObjectURL(objectUrl);
}

/**
 * Download the hashed research record for a completed run as a PDF.
 * Returns the record's SHA-256 (matches the JSON export), or null if the header is missing.
 */
export async function downloadResearchRecordPdf(
  runId: string,
  ticker?: string,
): Promise<string | null> {
  const url = `${getApiUrl()}/api/v1/compliance/runs/${runId}/research-record.pdf`;
  const authHeaders = await getAuthHeaders();
  const res = await fetch(url, { headers: authHeaders, cache: "no-store" });
  if (!res.ok) {
    throw new ApiRequestError(await parseError(res), res.status);
  }
  saveBlob(await res.blob(), `quorum-research-record-${(ticker ?? runId).toLowerCase()}.pdf`);
  return res.headers.get("X-Content-SHA256");
}

export function getAnalysisStreamUrl(runId: string): string {
  return `${getApiUrl()}/api/v1/analysis/runs/${runId}/stream`;
}

export async function exportOrgData(): Promise<Record<string, unknown>> {
  return apiFetch<Record<string, unknown>>("/api/v1/compliance/export");
}

export async function getAuditLog(params?: {
  limit?: number;
  offset?: number;
  action?: string;
}): Promise<AuditLogEntry[]> {
  const search = new URLSearchParams();
  if (params?.limit != null) search.set("limit", String(params.limit));
  if (params?.offset != null) search.set("offset", String(params.offset));
  if (params?.action) search.set("action", params.action);
  const query = search.toString();
  return apiFetch<AuditLogEntry[]>(
    `/api/v1/admin/audit-log${query ? `?${query}` : ""}`,
  );
}

export async function requestDataDeletion(reason?: string): Promise<DataDeletionResponse> {
  return apiFetch<DataDeletionResponse>("/api/v1/compliance/data-deletion-request", {
    method: "POST",
    body: JSON.stringify({ reason: reason ?? null }),
  });
}

export async function getBillingUsage(): Promise<BillingUsage> {
  return apiFetch<BillingUsage>("/api/v1/billing/usage");
}

export async function createBillingCheckout(plan?: string): Promise<CheckoutResponse> {
  const origin = typeof window !== "undefined" ? window.location.origin : "";
  return apiFetch<CheckoutResponse>("/api/v1/billing/checkout", {
    method: "POST",
    body: JSON.stringify({
      plan: plan ?? "pro",
      success_url: origin ? `${origin}/settings?checkout=success` : undefined,
      cancel_url: origin ? `${origin}/pricing?checkout=cancel` : undefined,
    }),
  });
}

export async function listAlerts(): Promise<AlertsListResult> {
  try {
    const data = await apiFetch<Alert[] | { items: Alert[] }>("/api/v1/watchlists/alerts");
    const items = Array.isArray(data) ? data : (data.items ?? []);
    return { items, endpointAvailable: true };
  } catch (err) {
    if (err instanceof ApiRequestError && err.status === 404) {
      return { items: [], endpointAvailable: false };
    }
    throw err;
  }
}

export async function acknowledgeAlert(alertId: string): Promise<Alert | null> {
  try {
    return await apiFetch<Alert>(`/api/v1/watchlists/alerts/${alertId}/acknowledge`, {
      method: "POST",
    });
  } catch (err) {
    if (err instanceof ApiRequestError && err.status === 404) {
      return null;
    }
    throw err;
  }
}

export async function listDocuments(): Promise<ResearchDocument[]> {
  return apiFetch("/api/v1/documents");
}

export async function uploadDocument(
  file: File,
  options: { tickers?: string; documentDate?: string } = {},
): Promise<ResearchDocument> {
  const form = new FormData();
  form.append("file", file);
  form.append("tickers", options.tickers ?? "");
  if (options.documentDate) form.append("document_date", options.documentDate);
  return apiFetch("/api/v1/documents", { method: "POST", body: form });
}

export async function deleteDocument(documentId: string): Promise<void> {
  await apiFetch(`/api/v1/documents/${documentId}`, { method: "DELETE" });
}

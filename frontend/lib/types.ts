export interface AnalysisRun {
  id: string;
  ticker_symbol: string;
  status: string;
  /** "live" | "degraded" | "stub" */
  mode: string;
  conviction: number | null;
  cost_usd: number | null;
  error_message?: string | null;
  started_at: string;
  completed_at: string | null;
  confidence_band?: string | null;
  aggregate_credibility?: number | null;
  contradictions?: Contradiction[];
  credibility_scores?: Record<string, number>;
  data_quality?: RunDataQuality;
}

/** Where stub evidence entered a run (backend: quorum.domain.data_quality). */
export interface RunDataQuality {
  llm?: "live" | "stub";
  evidence_count?: number;
  stub_evidence_count?: number;
  sources?: Record<
    string,
    { items: number; stub_items: number; stub: boolean; reasons: string[] }
  >;
  /**
   * Sources that returned nothing. "no_data": the vendor has nothing for the symbol
   * (an honest gap). "unavailable": unreachable, so the run is degraded.
   */
  declined_sources?: Record<
    string,
    { reason: "no_data" | "unavailable"; detail: string }
  >;
}

export interface Contradiction {
  topic: string;
  side_a: string;
  side_b: string;
  severity: "high" | "medium" | "low" | string;
}

export interface AnalysisRunListResponse {
  items: AnalysisRun[];
  total: number;
  limit: number;
  offset: number;
}

export interface Claim {
  id: string;
  agent: string;
  text: string;
  stance: string;
  confidence: number;
  evidence_ids: string[];
}

export interface EvidenceItem {
  id: string;
  source_type: string;
  source_ref: string;
  span: string | null;
  content: string;
  retrieved_at: string;
  stub?: boolean;
  credibility_score?: number | null;
}

export interface RunEvent {
  id?: string;
  type: string;
  agent?: string;
  step_order?: number;
  status?: string;
  conviction?: number;
  confidence_band?: string;
  error?: string;
  transcript?: string;
  round?: number;
  receivedAt?: string;
  pending_nodes?: string[];
  run_id?: string;
}

export interface ClaimPreview {
  agent: string;
  text: string;
  stance: string;
  confidence: number;
  evidence_ids: string[];
}

export interface InterruptState {
  run_id: string;
  status: string;
  pending_nodes: string[];
  awaiting_review: boolean;
  ticker: string;
  trade_date: string | null;
  draft_decision: Record<string, unknown> | null;
  risk_assessment: string | null;
  bull_thesis: string | null;
  bear_thesis: string | null;
  claims_preview: ClaimPreview[];
  claim_count: number;
}

export interface ResumeRunRequest {
  action: string;
  conviction: number;
  thesis_override?: string | null;
  notes?: string | null;
}

export const RUN_STATUS_PILL_STYLES: Record<string, string> = {
  completed: "bg-success/15 text-success ring-success/30",
  failed: "bg-destructive/15 text-destructive ring-destructive/30",
  running: "bg-accent/15 text-accent ring-accent/30",
  pending: "bg-surface-raised text-muted-foreground ring-border/60",
  awaiting_review: "bg-amber-500/15 text-amber-400 ring-amber-500/30",
};

export interface DecisionOutcome {
  id: string;
  horizon: string;
  realized_return: number;
  benchmark_return: number;
  was_correct: boolean;
  returns_source?: "price_series" | "stub" | null;
  measured_at: string;
}

export interface DecisionLesson {
  id: string;
  text: string;
  embedding_source?: "google" | "stub" | null;
  created_at: string;
}

export interface DecisionSummary {
  id: string;
  analysis_run_id: string;
  ticker: string;
  action: string;
  conviction: number;
  thesis_summary: string;
  dissent_summary: string;
  decided_at: string;
  shipped_to?: "ic" | "client" | "internal" | null;
  shipped_at?: string | null;
  created_at: string;
}

export interface DecisionDetail {
  decision: DecisionSummary;
  outcomes: DecisionOutcome[];
  lesson: DecisionLesson | null;
}

export interface DecisionListResponse {
  items: DecisionDetail[];
  total: number;
  limit: number;
  offset: number;
}

/** Flattened row for journal table display */
export interface Decision {
  id: string;
  analysis_run_id: string;
  ticker: string;
  action: string;
  conviction: number;
  decided_at: string;
  thesis_summary: string;
  dissent_summary: string;
  shipped_to?: "ic" | "client" | "internal" | null;
  shipped_at?: string | null;
  outcomes: DecisionOutcome[];
  lesson: DecisionLesson | null;
  outcome?: {
    was_correct: boolean;
    realized_return?: number;
    horizon?: string;
  };
}

export interface Calibration {
  hit_rate: number;
  total_outcomes?: number;
  correct_outcomes?: number;
  by_horizon: Record<string, number>;
  rolling_30d: number;
  rolling_30d_accuracy?: number;
}

export interface Watchlist {
  id: string;
  name: string;
  created_by: string | null;
  created_at: string;
}

export interface WatchlistItem {
  id: string;
  watchlist_id: string;
  ticker_symbol: string;
  added_at: string;
}

export interface Report {
  id: string;
  analysis_run_id: string;
  format: string;
  expires_at: string;
  watermark: string;
  created_at: string;
  download_url: string;
  email_status?: string | null;
}

export interface GenerateReportOptions {
  format?: "html" | "pdf";
  send_email?: boolean;
  email?: string;
}

export interface SendReportResponse {
  status: string;
  email: string;
  provider?: string | null;
}

export interface PmDecision {
  rating: string;
  thesis: string;
  dissent: string;
  conviction: number | null;
}

export interface ApiError {
  detail: string;
}

export interface AuthMe {
  user_id: string;
  org_id: string;
  role: string;
  email: string;
  org_name?: string | null;
  clerk_org_id?: string | null;
}

export interface Alert {
  id: string;
  watchlist_item_id: string;
  analysis_run_id: string;
  alert_type: string;
  message: string;
  created_at: string;
  acknowledged_at: string | null;
}

export interface AlertsListResult {
  items: Alert[];
  endpointAvailable: boolean;
}

export interface UsageRecord {
  id: string;
  metric: string;
  quantity: number;
  recorded_at: string;
}

export interface Subscription {
  id: string;
  plan: string;
  status: string;
  current_period_end: string | null;
}

export interface BillingUsage {
  total_analysis_runs: number;
  records: UsageRecord[];
  subscription: Subscription | null;
  stub?: boolean;
}

export interface CheckoutResponse {
  url: string;
  stub?: boolean;
  label?: string | null;
  message?: string | null;
  plan?: string | null;
}

export interface DataDeletionResponse {
  request_id: string;
  status: string;
  message: string;
}

export interface AuditLogEntry {
  id: string;
  actor_user_id: string | null;
  action: string;
  resource_type: string;
  resource_id: string | null;
  metadata: Record<string, unknown>;
  created_at: string;
}

export type ResearchDocumentStatus = "pending" | "processing" | "ready" | "failed";

export interface ResearchDocument {
  id: string;
  filename: string;
  content_type: string;
  size_bytes: number;
  sha256: string;
  tickers: string[];
  document_date: string | null;
  status: ResearchDocumentStatus;
  error_message: string | null;
  page_count: number | null;
  chunk_count: number | null;
  created_at: string;
  duplicate: boolean;
}

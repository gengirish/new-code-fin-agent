export interface AnalysisRun {
  id: string;
  ticker_symbol: string;
  status: string;
  mode: string;
  conviction: number | null;
  cost_usd: number | null;
  error_message?: string | null;
  started_at: string;
  completed_at: string | null;
}

export interface Claim {
  id: string;
  agent: string;
  text: string;
  stance: string;
  confidence: number;
  evidence_ids: string[];
}

export interface RunEvent {
  id?: string;
  type: string;
  agent?: string;
  step_order?: number;
  status?: string;
  conviction?: number;
  error?: string;
  transcript?: string;
  round?: number;
  receivedAt?: string;
}

export interface DecisionOutcome {
  id: string;
  horizon: string;
  realized_return: number;
  benchmark_return: number;
  was_correct: boolean;
  measured_at: string;
}

export interface DecisionLesson {
  id: string;
  text: string;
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

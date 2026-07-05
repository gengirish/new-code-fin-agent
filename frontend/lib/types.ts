export interface AnalysisRun {
  id: string;
  ticker_symbol: string;
  status: string;
  mode: string;
  conviction: number | null;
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
}

export interface Decision {
  id: string;
  ticker: string;
  action: string;
  conviction: number;
  decided_at: string;
  thesis_summary?: string;
  outcome?: {
    was_correct: boolean;
    realized_return?: number;
    horizon?: string;
  };
}

export interface Calibration {
  hit_rate: number;
  by_horizon: Record<string, number>;
  rolling_30d: number;
}

export interface ApiError {
  detail: string;
}

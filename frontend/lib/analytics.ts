import posthog from "posthog-js";
import { envUrl, envValue } from "./env";

let initialized = false;

/** Fundraising metrics — see docs/YC_GO_TO_MARKET.md § PostHog */
export const FundraisingEvents = {
  ANALYSIS_RUN_STARTED: "analysis_run_started",
  ANALYSIS_RUN_COMPLETED: "analysis_run_completed",
  PROVENANCE_CLAIM_VIEWED: "provenance_claim_viewed",
  REPORT_GENERATED: "report_generated",
  REPORT_DOWNLOADED: "report_downloaded",
  THESIS_SHIPPED_TO_IC: "thesis_shipped_to_ic",
  JOURNAL_VIEWED: "journal_viewed",
} as const;

export type FundraisingEventName =
  (typeof FundraisingEvents)[keyof typeof FundraisingEvents];

function posthogProjectKey(): string | undefined {
  return (
    envValue(process.env.NEXT_PUBLIC_POSTHOG_KEY) ??
    envValue(process.env.NEXT_PUBLIC_POSTHOG_PROJECT_TOKEN)
  );
}

export function initPostHog(): void {
  const key = posthogProjectKey();
  if (!key || initialized) {
    return;
  }

  posthog.init(key, {
    api_host: envUrl(process.env.NEXT_PUBLIC_POSTHOG_HOST, "https://us.i.posthog.com"),
    defaults: "2026-05-30",
    capture_pageview: true,
    capture_pageleave: true,
  });
  initialized = true;
}

export function isPostHogReady(): boolean {
  return initialized;
}

export function identifyUser(
  userId: string,
  traits?: Record<string, unknown>,
): void {
  if (!initialized) return;
  posthog.identify(userId, traits);
}

export function groupOrganization(
  orgId: string,
  traits?: Record<string, unknown>,
): void {
  if (!initialized) return;
  posthog.group("organization", orgId, traits);
}

export function trackEvent(
  name: string,
  props?: Record<string, unknown>,
): void {
  if (!initialized) return;
  posthog.capture(name, props);
}

export function trackFundraisingEvent(
  name: FundraisingEventName,
  props?: Record<string, unknown>,
): void {
  trackEvent(name, { metric_family: "fundraising", ...props });
}

/** Metric 1 — time from run start to completed thesis */
export function trackAnalysisRunStarted(props: {
  run_id: string;
  ticker: string;
}): void {
  trackFundraisingEvent(FundraisingEvents.ANALYSIS_RUN_STARTED, props);
}

export function trackAnalysisRunCompleted(props: {
  run_id: string;
  ticker: string;
  mode: string;
  conviction: number | null;
  time_to_thesis_seconds: number | null;
  cost_usd: number | null;
  claim_count: number;
}): void {
  trackFundraisingEvent(FundraisingEvents.ANALYSIS_RUN_COMPLETED, props);
}

/** Metric 2 — trust / provenance engagement */
export function trackProvenanceClaimViewed(props: {
  run_id: string;
  claim_id: string;
  agent: string;
  evidence_count: number;
}): void {
  trackFundraisingEvent(FundraisingEvents.PROVENANCE_CLAIM_VIEWED, props);
}

/** Metric 3 — thesis shipped to IC (retention proxy) */
export function trackThesisShippedToIc(props: {
  run_id: string;
  ticker: string;
  action: string;
  conviction: number | null;
  destination: "ic" | "client" | "internal";
}): void {
  trackFundraisingEvent(FundraisingEvents.THESIS_SHIPPED_TO_IC, props);
}

/** Metric 4 — report + cost path */
export function trackReportGenerated(props: {
  run_id: string;
  ticker: string;
}): void {
  trackFundraisingEvent(FundraisingEvents.REPORT_GENERATED, props);
}

export function trackReportDownloaded(props: {
  run_id: string;
  ticker: string;
}): void {
  trackFundraisingEvent(FundraisingEvents.REPORT_DOWNLOADED, props);
}

/** Journal flywheel proof — calibration snapshot on view */
export function trackJournalViewed(props: {
  hit_rate: number | null;
  rolling_30d: number | null;
  total_outcomes: number | null;
  decision_count: number;
}): void {
  trackFundraisingEvent(FundraisingEvents.JOURNAL_VIEWED, props);
}

export function secondsBetween(
  startedAt: string | null | undefined,
  completedAt: string | null | undefined,
): number | null {
  if (!startedAt || !completedAt) return null;
  const start = Date.parse(startedAt);
  const end = Date.parse(completedAt);
  if (Number.isNaN(start) || Number.isNaN(end) || end < start) return null;
  return Math.round((end - start) / 1000);
}

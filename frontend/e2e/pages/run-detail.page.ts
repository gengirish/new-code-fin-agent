import type { Locator, Page } from "@playwright/test";

export class RunDetailPage {
  readonly status: Locator;
  readonly liveIndicator: Locator;
  readonly stubBanner: Locator;
  readonly conviction: Locator;
  readonly agentSteps: Locator;
  readonly trustClaims: Locator;

  constructor(readonly page: Page) {
    this.status = page.getByTestId("run-status");
    this.liveIndicator = page.getByTestId("run-live-indicator");
    this.stubBanner = page.getByTestId("stub-mode-banner");
    this.conviction = page.getByTestId("run-conviction");
    this.agentSteps = page.getByTestId("agent-step-item");
    this.trustClaims = page.getByTestId("trust-claim-item");
  }

  async waitForCompleted(timeoutMs = 90_000) {
    await this.status.filter({ hasText: /completed/i }).waitFor({ timeout: timeoutMs });
  }
}

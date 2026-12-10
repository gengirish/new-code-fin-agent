import { expect, type Locator, type Page } from "@playwright/test";

export class RunDetailPage {
  readonly status: Locator;
  readonly liveIndicator: Locator;
  readonly stubBanner: Locator;
  readonly conviction: Locator;
  readonly agentSteps: Locator;
  readonly trustClaims: Locator;
  readonly debateFeed: Locator;
  readonly debateItems: Locator;
  readonly pmDecision: Locator;
  readonly shipButton: Locator;
  readonly shipDone: Locator;
  readonly generateReportButton: Locator;
  readonly downloadReportLink: Locator;
  readonly sendReportButton: Locator;
  readonly reportEmailStatus: Locator;
  readonly provenanceDrawer: Locator;
  readonly downloadResearchRecordButton: Locator;
  readonly researchRecordSha: Locator;

  constructor(readonly page: Page) {
    this.status = page.getByTestId("run-status");
    this.liveIndicator = page.getByTestId("run-live-indicator");
    this.stubBanner = page.getByTestId("stub-mode-banner");
    this.conviction = page.getByTestId("run-conviction");
    this.agentSteps = page.getByTestId("agent-step-item");
    this.trustClaims = page.getByTestId("trust-claim-item");
    this.debateFeed = page.getByTestId("debate-feed");
    this.debateItems = page.getByTestId("debate-feed-item");
    this.pmDecision = page.getByTestId("pm-decision-card");
    this.shipButton = page.getByTestId("shipped-to-ic-button");
    this.shipDone = page.getByTestId("shipped-to-ic-done");
    this.generateReportButton = page.getByTestId("generate-report-button");
    this.downloadReportLink = page.getByTestId("download-report-link");
    this.sendReportButton = page.getByTestId("send-report-button");
    this.reportEmailStatus = page.getByTestId("report-email-status");
    this.provenanceDrawer = page.getByTestId("provenance-drawer");
    this.downloadResearchRecordButton = page.getByTestId("download-research-record-button");
    this.researchRecordSha = page.getByTestId("research-record-sha");
  }

  async waitForCompleted(timeoutMs = 90_000) {
    await this.status.filter({ hasText: /completed/i }).waitFor({ timeout: timeoutMs });
  }

  async waitForShipReady(timeoutMs = 20_000) {
    await expect(this.shipButton).toBeEnabled({ timeout: timeoutMs });
  }

  async shipToIc(destination: "ic" | "client" | "internal" = "ic") {
    await this.waitForShipReady();
    if (destination !== "ic") {
      await this.page.getByLabel("Ship destination").selectOption(destination);
    }
    await this.shipButton.click();
    await expect(this.shipDone).toBeVisible();
    await expect(this.shipDone).toContainText(/Marked shipped/i);
  }

  async generateReport() {
    await this.generateReportButton.click();
    await expect(this.generateReportButton).toHaveText(/Report ready/i, { timeout: 30_000 });
    await expect(this.downloadReportLink).toBeVisible();
    await expect(this.sendReportButton).toBeVisible();
  }

  async emailReport() {
    await this.sendReportButton.click();
    await expect(this.reportEmailStatus).toBeVisible({ timeout: 15_000 });
  }

  async openProvenanceForFirstClaim() {
    const firstClaim = this.trustClaims.first();
    await firstClaim.click();
    await expect(this.provenanceDrawer).toBeVisible();
  }
}

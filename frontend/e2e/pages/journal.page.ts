import type { Locator, Page } from "@playwright/test";

export class JournalPage {
  readonly heading: Locator;
  readonly stats: Locator;
  readonly calibration: Locator;
  readonly decisionLog: Locator;

  constructor(readonly page: Page) {
    this.heading = page.getByRole("heading", { name: "Journal" });
    this.stats = page.getByTestId("journal-stats");
    this.calibration = page.getByTestId("journal-calibration");
    this.decisionLog = page.getByTestId("journal-decision-log");
  }

  async goto() {
    await this.page.goto("/journal");
  }

  rowForTicker(ticker: string) {
    return this.decisionLog.locator("tbody tr").filter({ hasText: ticker }).first();
  }

  detailLinkForTicker(ticker: string) {
    return this.rowForTicker(ticker).getByTestId("journal-detail-link");
  }

  async expandRowForTicker(ticker: string) {
    const row = this.rowForTicker(ticker);
    await row.click();
    return row;
  }
}

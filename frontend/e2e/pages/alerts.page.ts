import type { Locator, Page } from "@playwright/test";

export class AlertsPage {
  readonly heading: Locator;
  readonly panel: Locator;
  readonly emptyState: Locator;

  constructor(readonly page: Page) {
    this.heading = page.getByRole("heading", { name: "Alerts" });
    this.panel = page.getByTestId("alerts-panel");
    this.emptyState = page.getByTestId("alerts-empty");
  }

  async goto() {
    await this.page.goto("/alerts");
  }
}

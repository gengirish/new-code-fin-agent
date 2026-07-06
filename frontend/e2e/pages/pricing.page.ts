import type { Locator, Page } from "@playwright/test";

export class PricingPage {
  readonly heading: Locator;
  readonly tiers: Locator;

  constructor(readonly page: Page) {
    this.heading = page.getByRole("heading", { name: "Pricing" });
    this.tiers = page.getByTestId("pricing-tiers");
  }

  async goto() {
    await this.page.goto("/pricing");
  }
}

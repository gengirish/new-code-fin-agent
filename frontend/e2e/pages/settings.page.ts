import type { Locator, Page } from "@playwright/test";

export class SettingsPage {
  readonly heading: Locator;
  readonly orgPanel: Locator;

  constructor(readonly page: Page) {
    this.heading = page.getByRole("heading", { name: "Settings" });
    this.orgPanel = page.getByTestId("settings-org-panel");
  }

  async goto() {
    await this.page.goto("/settings");
  }
}

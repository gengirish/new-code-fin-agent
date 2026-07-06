import type { Locator, Page } from "@playwright/test";

export class HomePage {
  readonly heading: Locator;
  readonly warRoomLink: Locator;
  readonly journalLink: Locator;
  readonly healthPanel: Locator;
  readonly disclaimer: Locator;

  constructor(readonly page: Page) {
    this.heading = page.getByRole("heading", {
      name: "Defensible theses your IC can actually ship",
    });
    this.warRoomLink = page.getByRole("link", { name: "Launch War Room" });
    this.journalLink = page.getByRole("link", { name: "Decision Journal" });
    this.healthPanel = page.getByTestId("api-health-panel");
    this.disclaimer = page.getByTestId("compliance-disclaimer");
  }

  async goto() {
    await this.page.goto("/");
  }
}

import type { Locator, Page } from "@playwright/test";

export class JournalDetailPage {
  readonly root: Locator;
  readonly thesisPanel: Locator;
  readonly dissentPanel: Locator;
  readonly outcomesSection: Locator;
  readonly warRoomLink: Locator;

  constructor(readonly page: Page) {
    this.root = page.getByTestId("decision-detail");
    this.thesisPanel = this.root.getByRole("heading", { name: "Thesis" });
    this.dissentPanel = this.root.getByRole("heading", { name: "Dissent" });
    this.outcomesSection = this.root.getByRole("heading", { name: "Outcomes" });
    this.warRoomLink = this.root.getByRole("link", { name: /View War Room run/i });
  }
}

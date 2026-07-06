import type { Locator, Page } from "@playwright/test";

export class WarRoomPage {
  readonly heading: Locator;
  readonly tickerInput: Locator;
  readonly submitButton: Locator;

  constructor(readonly page: Page) {
    this.heading = page.getByRole("heading", { name: "War Room" });
    this.tickerInput = page.getByTestId("war-room-ticker-input");
    this.submitButton = page.getByTestId("war-room-submit");
  }

  async goto() {
    await this.page.goto("/war-room");
  }

  async startRun(ticker: string) {
    await this.tickerInput.fill(ticker);
    await this.submitButton.click();
  }
}

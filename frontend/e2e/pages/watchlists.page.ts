import type { Locator, Page } from "@playwright/test";

export class WatchlistsPage {
  readonly heading: Locator;
  readonly sidebar: Locator;
  readonly createToggle: Locator;
  readonly nameInput: Locator;
  readonly tickerInput: Locator;

  constructor(readonly page: Page) {
    this.heading = page.getByRole("heading", { name: "Watchlists" });
    this.sidebar = page.getByTestId("watchlist-sidebar");
    this.createToggle = page.getByTestId("watchlist-create-toggle");
    this.nameInput = page.getByTestId("watchlist-name-input");
    this.tickerInput = page.getByTestId("watchlist-ticker-input");
  }

  async goto() {
    await this.page.goto("/watchlists");
  }

  async createWatchlist(name: string) {
    await this.createToggle.click();
    await this.nameInput.fill(name);
    await this.sidebar.getByRole("button", { name: "Create" }).click();
  }

  async addTicker(ticker: string) {
    await this.tickerInput.fill(ticker);
    await this.page.getByRole("button", { name: "Add" }).click();
  }

  tickerRow(ticker: string) {
    return this.page.locator("li").filter({ hasText: ticker });
  }
}

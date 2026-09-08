import type { Locator, Page } from "@playwright/test";

export class WatchlistsPage {
  readonly heading: Locator;
  readonly sidebar: Locator;
  readonly createToggle: Locator;
  readonly createSubmit: Locator;
  readonly nameInput: Locator;
  readonly tickerInput: Locator;

  constructor(readonly page: Page) {
    this.heading = page.getByRole("heading", { name: "Watchlists" });
    this.sidebar = page.getByTestId("watchlist-sidebar");
    this.createToggle = page.getByTestId("watchlist-create-toggle");
    this.createSubmit = page.getByTestId("watchlist-create-submit");
    this.nameInput = page.getByTestId("watchlist-name-input");
    this.tickerInput = page.getByTestId("watchlist-ticker-input");
  }

  async goto() {
    await this.page.goto("/watchlists");
  }

  async createWatchlist(name: string) {
    await this.createToggle.click();
    await this.nameInput.fill(name);
    await this.createSubmit.click();
    // The panel on the right re-renders onto the newly created list once the
    // watchlists query refetches. Wait for that switch, otherwise a following
    // addTicker() types into the previous list's form mid-transition.
    await this.page.getByRole("heading", { name, level: 2 }).waitFor();
    await this.tickerInput.waitFor({ state: "visible" });
  }

  async addTicker(ticker: string) {
    await this.tickerInput.fill(ticker);
    await this.page.getByRole("button", { name: "Add" }).click();
  }

  tickerRow(ticker: string) {
    return this.page.locator("li").filter({ hasText: ticker });
  }
}

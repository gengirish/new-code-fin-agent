import { expect, test } from "@playwright/test";

import { WatchlistsPage } from "../pages/watchlists.page";

test.describe("Watchlists", () => {
  test("create watchlist and add ticker", async ({ page }) => {
    const watchlists = new WatchlistsPage(page);
    const listName = `E2E ${Date.now()}`;

    await watchlists.goto();
    await expect(watchlists.heading).toBeVisible();

    await watchlists.createWatchlist(listName);
    await expect(watchlists.sidebar.getByText(listName)).toBeVisible();

    await watchlists.addTicker("NVDA");
    await expect(watchlists.tickerRow("NVDA")).toBeVisible({ timeout: 10_000 });
  });
});

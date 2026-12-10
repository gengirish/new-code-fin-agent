/**
 * D7 UI regression (QA 09/12/2026): no "0 tickers" / "0 recorded theses"
 * while data is loading, and an error state instead of a 0 on failure.
 *
 * Self-contained (page.route mocks). Run with E2E_SKIP_PREPARE=1 E2E_SKIP_HEALTH_WAIT=1.
 */
import { expect, test, type Page, type Route } from "@playwright/test";

// The app registers a Serwist service worker; once active it refetches API calls
// itself and page.route() cannot answer them (intermittent "Failed to fetch").
test.use({ serviceWorkers: "block" });

const API = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").trim();

/** Hold every API response until release() so the loading state is observable. */
async function holdApi(page: Page, respond: (path: string, route: Route) => Promise<void>) {
  const held: (() => Promise<void>)[] = [];
  let open = false;
  await page.route(`${API}/**`, (route) => {
    const path = new URL(route.request().url()).pathname;
    const go = () => respond(path, route);
    if (open) return go();
    held.push(go);
  });
  return async () => {
    open = true;
    await Promise.all(held.splice(0).map((go) => go()));
  };
}

test("journal shows skeletons, not '0 recorded theses', until decisions load", async ({ page }) => {
  const release = await holdApi(page, (path, route) =>
    path === "/api/v1/journal/decisions"
      ? route.fulfill({ json: { items: [], total: 0, limit: 50, offset: 0 } })
      : route.fulfill({ status: 404, json: { detail: "not mocked" } }),
  );
  await page.goto("/journal");
  const count = page.getByTestId("journal-thesis-count");
  await expect(count.getByTestId("skeleton")).toBeVisible();
  await expect(count).not.toContainText("0 recorded");
  await release();
  await expect(count).toContainText("0 recorded theses");
});

test("journal shows an error state when decisions fail to load", async ({ page }) => {
  await page.route(`${API}/**`, (route) =>
    route.fulfill({ status: 500, json: { detail: "boom" } }),
  );
  await page.goto("/journal");
  await expect(page.getByTestId("journal-decisions-error")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByTestId("journal-thesis-count")).toContainText("Could not load");
  await expect(page.getByTestId("journal-thesis-count")).not.toContainText("0 recorded");
});

test("watchlist shows a skeleton, not '0 tickers', until items load", async ({ page }) => {
  const release = await holdApi(page, (path, route) => {
    if (path === "/api/v1/watchlists")
      return route.fulfill({
        json: [{ id: "w1", name: "Core", created_at: "2026-12-01T00:00:00Z" }],
      });
    if (path === "/api/v1/watchlists/w1/items")
      return route.fulfill({
        json: [{ id: "i1", ticker_symbol: "MSFT", added_at: "2026-12-01T00:00:00Z" }],
      });
    return route.fulfill({ status: 404, json: { detail: "not mocked" } });
  });
  await page.goto("/watchlists");
  await expect(page.getByTestId("watchlist-detail-loading")).toBeVisible();
  await expect(page.getByText(/\b0 tickers\b/)).toHaveCount(0);
  await release();
  await expect(page.getByTestId("watchlist-ticker-count")).toContainText("1 ticker");
});

/**
 * D1 / D13 UI regression (QA 09/12/2026): an outcome with no benchmark data is
 * shown as "No benchmark data" with "—", never "0.0%" and "Miss"; horizons render
 * 1w, 1m, 3m; hit rate counts scored outcomes only.
 *
 * Self-contained: every API call is answered by page.route, so no backend is
 * needed. Run with E2E_SKIP_PREPARE=1 E2E_SKIP_HEALTH_WAIT=1.
 */
import { expect, test } from "@playwright/test";

import { DECISION_ID, mockApi } from "../fixtures/journal-unscored";

// The app registers a Serwist service worker; once active it refetches API calls
// itself and page.route() cannot answer them (intermittent "Failed to fetch").
test.use({ serviceWorkers: "block" });

test.describe("Journal — unscored outcomes (D1, D13)", () => {
  test.beforeEach(async ({ page }) => {
    await mockApi(page);
  });

  test("decision detail shows 'No benchmark data' and '—', ordered 1w, 1m, 3m", async ({
    page,
  }) => {
    await page.goto(`/journal/${DECISION_ID}`);
    const rows = page.getByTestId("decision-detail").locator("tbody tr");
    await expect(rows).toHaveCount(3);

    await expect(rows.locator("td:first-child")).toHaveText(["1w", "1m", "3m"]);

    const week = rows.nth(0);
    await expect(week.getByTestId("outcome-result")).toHaveText(/No benchmark data/i);
    await expect(week.getByTestId("outcome-result")).toHaveAttribute("data-result", "unscored");
    const benchmark = week.getByTestId("outcome-benchmark");
    await expect(benchmark).toContainText("—");
    await expect(benchmark).not.toContainText("%"); // was "0.0%" before the fix
    await expect(week).not.toContainText(/Miss/i);

    await expect(rows.nth(1).getByTestId("outcome-result")).toHaveText(/Correct/i);
    await expect(rows.nth(2).getByTestId("outcome-result")).toHaveText(/Stub data/i);
  });

  test("journal stats count scored outcomes only", async ({ page }) => {
    await page.goto("/journal");
    const stats = page.getByTestId("journal-stats");
    await expect(stats).toContainText("100%"); // hit rate over 1 scored outcome
    await expect(stats).toContainText("1/1");
    await expect(stats).toContainText(/2 unscored/i);
    await expect(stats).not.toContainText("NaN");
    // Rolling 30d has nothing scored → "—", not "0%".
    const rolling = stats.locator("> div").filter({ hasText: "Rolling 30d" });
    await expect(rolling).toContainText("—");
    await expect(rolling).not.toContainText("0%");
    // The list row badge reflects the 1w outcome, which is unscored.
    await expect(page.getByTestId("outcome-result").first()).toHaveText(/No benchmark data/i);
  });
});

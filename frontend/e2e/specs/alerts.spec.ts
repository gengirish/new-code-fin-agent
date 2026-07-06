import { expect, test } from "@playwright/test";

import { AlertsPage } from "../pages/alerts.page";

test.describe("Alerts", () => {
  test("shows empty state with watchlist CTA", async ({ page }) => {
    const alerts = new AlertsPage(page);
    await alerts.goto();

    await expect(alerts.heading).toBeVisible();
    await expect(alerts.panel).toBeVisible();
    await expect(alerts.emptyState).toBeVisible();
    await expect(alerts.emptyState).toContainText(/no alerts yet/i);
    await expect(page.getByRole("link", { name: /Manage watchlists/i })).toBeVisible();
  });
});

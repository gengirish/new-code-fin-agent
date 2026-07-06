import { expect, test } from "@playwright/test";

import { SettingsPage } from "../pages/settings.page";

test.describe("Settings", () => {
  test("loads org context from dev auth token", async ({ page }) => {
    const settings = new SettingsPage(page);
    await settings.goto();

    await expect(settings.heading).toBeVisible();
    await expect(settings.orgPanel).toBeVisible({ timeout: 20_000 });
    await expect(settings.orgPanel).toContainText("E2E Test Org");
    await expect(settings.orgPanel).toContainText("analyst");
    await expect(page.getByText(/Admin role required/i)).toBeVisible();
  });
});

import { expect, test } from "@playwright/test";

import { HomePage } from "../pages/home.page";

test.describe("Home marketing", () => {
  test("hero CTAs link to war room and journal", async ({ page }) => {
    const home = new HomePage(page);
    await home.goto();

    await expect(home.warRoomLink).toBeVisible();
    await expect(home.journalLink).toBeVisible();

    await home.warRoomLink.click();
    await expect(page).toHaveURL(/\/war-room$/);
    await expect(page.getByRole("heading", { name: "War Room" })).toBeVisible();

    await home.goto();
    await home.journalLink.click();
    await expect(page).toHaveURL(/\/journal$/);
    await expect(page.getByRole("heading", { name: "Journal" })).toBeVisible();
  });

  test("product pillars describe provenance, debate, and audit", async ({ page }) => {
    const home = new HomePage(page);
    await home.goto();

    await expect(page.getByRole("heading", { name: "Provenance-first" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Adversarial debate" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Audit-ready" })).toBeVisible();
  });
});

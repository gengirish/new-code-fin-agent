import { expect, test } from "@playwright/test";

import { PricingPage } from "../pages/pricing.page";

test.describe("Pricing", () => {
  test("displays tier cards and upgrade CTA", async ({ page }) => {
    const pricing = new PricingPage(page);
    await pricing.goto();

    await expect(pricing.heading).toBeVisible();
    await expect(pricing.tiers).toBeVisible();
    await expect(page.getByRole("heading", { name: "Free" })).toBeVisible();
    await expect(page.getByRole("button", { name: /Upgrade to Pro/i })).toBeVisible();
    await expect(page.getByRole("link", { name: /Contact sales/i })).toBeVisible();
  });
});

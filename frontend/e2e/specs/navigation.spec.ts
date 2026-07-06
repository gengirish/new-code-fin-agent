import { expect, test } from "@playwright/test";

import { NAV_ROUTES, navigateViaSidebar } from "../helpers/navigation";
import { HomePage } from "../pages/home.page";

test.describe("Navigation", () => {
  test("sidebar links resolve for all product routes", async ({ page }) => {
    const home = new HomePage(page);
    await home.goto();

    for (const route of NAV_ROUTES) {
      await navigateViaSidebar(page, route.label);
      await expect(page).toHaveURL(new RegExp(`${route.path.replace("/", "\\/")}$`));
      await expect(page.getByRole("heading", { name: route.heading })).toBeVisible();
    }
  });

  test("pricing is reachable without auth gate", async ({ page }) => {
    await page.goto("/pricing");
    await expect(page.getByRole("heading", { name: "Pricing" })).toBeVisible();
    await expect(page.getByTestId("pricing-tiers")).toBeVisible();
    await expect(page.getByRole("heading", { name: "Pro" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Enterprise" })).toBeVisible();
  });
});

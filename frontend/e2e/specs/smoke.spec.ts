import { expect, test } from "@playwright/test";

import { HomePage } from "../pages/home.page";
import { WarRoomPage } from "../pages/war-room.page";

test.describe("Smoke", () => {
  test("landing page shows hero and healthy API", async ({ page }) => {
    const home = new HomePage(page);
    await home.goto();

    await expect(home.heading).toBeVisible();
    await expect(home.healthPanel).toBeVisible();
    await expect(home.healthPanel).toContainText("API");
    await expect(home.healthPanel).toContainText("ok");
    await expect(home.healthPanel).toContainText("Database");
    await expect(home.healthPanel).toContainText("up");
    await expect(home.healthPanel).toContainText("Redis");
  });

  test("sidebar navigation links resolve", async ({ page }) => {
    const home = new HomePage(page);
    await home.goto();

    const routes = [
      { label: "War Room", path: /\/war-room$/, heading: "War Room" },
      { label: "Journal", path: /\/journal$/, heading: "Journal" },
      { label: "Watchlists", path: /\/watchlists$/, heading: "Watchlists" },
      { label: "Alerts", path: /\/alerts$/, heading: "Alerts" },
    ] as const;

    for (const route of routes) {
      await page.getByRole("link", { name: route.label, exact: true }).click();
      await expect(page).toHaveURL(route.path);
      await expect(page.getByRole("heading", { name: route.heading })).toBeVisible();
    }
  });

  test("war room form starts a run and navigates to run detail", async ({ page }) => {
    const warRoom = new WarRoomPage(page);
    await warRoom.goto();
    await warRoom.startRun("AAPL");

    await expect(page).toHaveURL(/\/war-room\/[0-9a-f-]+$/i);
    await expect(page.getByTestId("run-status")).toBeVisible();
    await expect(page.getByTestId("run-ticker")).toContainText("AAPL");
  });
});

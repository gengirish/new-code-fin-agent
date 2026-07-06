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

    await page.getByRole("link", { name: "War Room" }).click();
    await expect(page).toHaveURL(/\/war-room$/);
    await expect(page.getByRole("heading", { name: "War Room" })).toBeVisible();

    await page.getByRole("link", { name: "Journal" }).click();
    await expect(page).toHaveURL(/\/journal$/);
    await expect(page.getByRole("heading", { name: "Journal" })).toBeVisible();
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

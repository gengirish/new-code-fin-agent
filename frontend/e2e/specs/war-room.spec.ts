import { expect, test } from "@playwright/test";

import { RunDetailPage } from "../pages/run-detail.page";
import { WarRoomPage } from "../pages/war-room.page";

test.describe.configure({ mode: "serial" });

test.describe("War Room journey", () => {
  test("stub run completes with claims and stub banner", async ({ page }) => {
    const warRoom = new WarRoomPage(page);
    const runDetail = new RunDetailPage(page);

    await warRoom.goto();
    await warRoom.startRun("AAPL");

    await expect(page).toHaveURL(/\/war-room\/[0-9a-f-]+$/i);
    await runDetail.waitForCompleted(90_000);

    await expect(runDetail.stubBanner).toBeVisible();
    await expect(runDetail.agentSteps.first()).toBeVisible({ timeout: 5_000 });
    await expect(runDetail.conviction).not.toHaveText("0%");
    await expect(runDetail.trustClaims.first()).toBeVisible({ timeout: 10_000 });
  });

  test("trust panel opens provenance drawer on claim click", async ({ page }) => {
    const warRoom = new WarRoomPage(page);
    const runDetail = new RunDetailPage(page);

    await warRoom.goto();
    await warRoom.startRun("MSFT");
    await runDetail.waitForCompleted(90_000);

    const firstClaim = runDetail.trustClaims.first();
    await firstClaim.click();
    await expect(page.getByTestId("provenance-drawer")).toBeVisible();
    await expect(page.getByRole("heading", { name: /Evidence provenance/i })).toBeVisible();
    await expect(page.getByText(/Source span/i).first()).toBeVisible();
  });

  test("completed run shows PM decision card", async ({ page }) => {
    const warRoom = new WarRoomPage(page);
    const runDetail = new RunDetailPage(page);

    await warRoom.goto();
    await warRoom.startRun("TSLA");
    await runDetail.waitForCompleted(90_000);

    await expect(page.getByTestId("pm-decision-card")).toBeVisible();
  });
});

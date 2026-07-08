import { expect, test } from "@playwright/test";

import { completeStubRun } from "../helpers/run-journey";

test.describe("Previous runs", () => {
  test("completed run appears in list and replays after reload", async ({ page }) => {
    const { runDetail } = await completeStubRun(page, "NVDA");
    const runUrl = page.url();

    await page.goto("/war-room");
    await expect(page.getByTestId("previous-runs-list")).toBeVisible();
    await expect(page.getByTestId("previous-run-row").first()).toBeVisible({ timeout: 15_000 });
    await expect(page.getByTestId("previous-run-row").first()).toContainText("NVDA");

    await page.reload();
    await page.goto(runUrl);
    await expect(runDetail.status).toHaveText(/completed/i);
    await expect(runDetail.agentSteps.first()).toBeVisible({ timeout: 15_000 });
  });
});

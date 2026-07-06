import { expect, test } from "@playwright/test";

import { JournalPage } from "../pages/journal.page";
import { RunDetailPage } from "../pages/run-detail.page";
import { WarRoomPage } from "../pages/war-room.page";

test.describe.configure({ mode: "serial" });

test.describe("Journal flywheel", () => {
  const ticker = "GOOG";

  test("completed run appears in journal and detail page", async ({ page }) => {
    const warRoom = new WarRoomPage(page);
    const runDetail = new RunDetailPage(page);
    const journal = new JournalPage(page);

    await warRoom.goto();
    await warRoom.startRun(ticker);
    await runDetail.waitForCompleted(120_000);

    await journal.goto();
    await expect(journal.stats).toBeVisible();
    await expect(journal.decisionLog).toBeVisible();

    const row = journal.rowForTicker(ticker);
    await expect(row).toBeVisible({ timeout: 15_000 });

    await journal.detailLinkForTicker(ticker).click();
    await expect(page).toHaveURL(/\/journal\/[0-9a-f-]+$/i);
    await expect(page.getByTestId("decision-detail")).toBeVisible();
    await expect(page.getByRole("heading", { name: ticker })).toBeVisible();
    await expect(page.getByRole("link", { name: /View War Room run/i })).toBeVisible();
  });
});

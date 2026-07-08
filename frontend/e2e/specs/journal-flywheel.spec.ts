import { expect, test } from "@playwright/test";

import { completeStubRun } from "../helpers/run-journey";
import { JournalPage } from "../pages/journal.page";

test.describe.configure({ mode: "serial" });

test.describe("Journal flywheel", () => {
  const ticker = "GOOG";

  test("completed run appears in journal and detail page", async ({ page }) => {
    await completeStubRun(page, ticker, 120_000);

    const journal = new JournalPage(page);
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

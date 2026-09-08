import { expect, test } from "@playwright/test";

import { completeStubRun } from "../helpers/run-journey";
import { JournalDetailPage } from "../pages/journal-detail.page";
import { JournalPage } from "../pages/journal.page";

test.describe.configure({ mode: "serial" });

test.describe("Journal depth", () => {
  const ticker = `JRNL${Date.now().toString().slice(-4)}`;

  test("stats and calibration panels render", async ({ page }) => {
    const journal = new JournalPage(page);
    await journal.goto();

    await expect(journal.heading).toBeVisible();
    await expect(journal.stats).toBeVisible();
    await expect(journal.stats.getByText(/Hit rate/i)).toBeVisible();
    await expect(journal.calibration).toBeVisible();
    // The by-horizon chart only renders once measured outcomes exist for the org.
    // The E2E fixture seeds runs and decisions but never outcomes, so the panel's
    // documented empty state is an equally valid render here.
    await expect(
      journal.calibration.getByText(
        /Calibration by horizon|No horizon calibration data yet/i,
      ),
    ).toBeVisible();
  });

  test("expanded row shows thesis and dissent inline", async ({ page }) => {
    await completeStubRun(page, ticker, 120_000);

    const journal = new JournalPage(page);
    await journal.goto();
    await expect(journal.rowForTicker(ticker)).toBeVisible({ timeout: 15_000 });

    await journal.expandRowForTicker(ticker);
    await expect(page.getByText(/Thesis summary/i)).toBeVisible();
    await expect(page.getByText(/Dissent summary/i)).toBeVisible();

    await journal.detailLinkForTicker(ticker).click();
    const detail = new JournalDetailPage(page);
    await expect(detail.root).toBeVisible();
    await expect(detail.thesisPanel).toBeVisible();
    await expect(detail.dissentPanel).toBeVisible();
    await expect(detail.outcomesSection).toBeVisible();
    await expect(detail.warRoomLink).toBeVisible();
  });
});

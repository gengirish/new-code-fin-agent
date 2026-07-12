import { expect, test } from "@playwright/test";

import { completeStubRun } from "../helpers/run-journey";
import { JournalPage } from "../pages/journal.page";

test.describe.configure({ mode: "serial" });

test.describe("War Room completion flows", () => {
  test("debate feed streams bull/bear and risk rounds", async ({ page }) => {
    const ticker = `DB${Date.now().toString().slice(-4)}`;
    const { runDetail } = await completeStubRun(page, ticker);

    await expect(runDetail.debateFeed).toBeVisible();
    await expect(runDetail.debateItems.first()).toBeVisible({ timeout: 10_000 });
    await expect(runDetail.debateFeed.getByText(/Debate floor/i)).toBeVisible();
  });

  test("ship to IC persists adoption state", async ({ page }) => {
    const ticker = `SH${Date.now().toString().slice(-4)}`;
    const { runDetail } = await completeStubRun(page, ticker);

    await runDetail.shipToIc("ic");
    await expect(runDetail.shipDone).toContainText(/IC/i);

    const journal = new JournalPage(page);
    await journal.goto();
    await expect(journal.rowForTicker(ticker)).toBeVisible({ timeout: 15_000 });
  });

  test("generate cited report after completion", async ({ page }) => {
    const ticker = `RP${Date.now().toString().slice(-4)}`;
    const { runDetail } = await completeStubRun(page, ticker);

    await expect(runDetail.page.getByRole("heading", { name: "Investment report" })).toBeVisible();
    await expect(runDetail.generateReportButton).toHaveText(/Generate PDF/i);

    const reportResponse = page.waitForResponse(
      (res) =>
        res.url().includes("/api/v1/reports/") && res.request().method() === "POST" && res.ok(),
    );
    await runDetail.generateReportButton.click();
    const response = await reportResponse;
    const body = (await response.json()) as { format: string; download_url: string };
    expect(body.format).toBe("pdf");
    expect(body.download_url).toMatch(/\/api\/v1\/reports\/[^/]+\/download$/);
    await expect(runDetail.downloadReportLink).toHaveText(/Download PDF/i);
    await expect(runDetail.sendReportButton).toBeVisible();
  });
});

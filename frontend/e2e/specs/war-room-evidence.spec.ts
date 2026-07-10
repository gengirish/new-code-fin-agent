import { expect, test } from "@playwright/test";

import { completeStubRun } from "../helpers/run-journey";
import { RunDetailPage } from "../pages/run-detail.page";

test.describe("War Room evidence coverage", () => {
  test("sentiment analyst claim cites social evidence in provenance", async ({ page }) => {
    const { runDetail } = await completeStubRun(page, "AAPL");
    await openSentimentProvenance(runDetail);

    await expect(page.getByTestId("provenance-source-type").filter({ hasText: /social/i })).toBeVisible();
    await expect(page.getByTestId("provenance-evidence-card").first()).toBeVisible();
  });

  test("provenance drawer shows multiple source types", async ({ page }) => {
    const { runDetail } = await completeStubRun(page, "MSFT");

    const claims = runDetail.trustClaims;
    await expect(claims.first()).toBeVisible({ timeout: 10_000 });
    const claimCount = await claims.count();
    expect(claimCount).toBeGreaterThan(1);

    await claims.first().click();
    await expect(runDetail.provenanceDrawer).toBeVisible();
    await expect(page.getByTestId("provenance-evidence-card").first()).toBeVisible({
      timeout: 10_000,
    });
  });

  test("agent timeline includes all four analyst roles", async ({ page }) => {
    const { runDetail } = await completeStubRun(page, "NVDA");
    const steps = runDetail.agentSteps;
    await expect(steps.first()).toBeVisible({ timeout: 10_000 });
    const joined = (await steps.allTextContents()).join(" ").toLowerCase();
    for (const role of ["sentiment", "fundamentals", "technical", "news"]) {
      expect(joined).toContain(role);
    }
  });
});

async function openSentimentProvenance(runDetail: RunDetailPage) {
  const sentimentClaim = runDetail.trustClaims.filter({ hasText: /sentiment/i }).first();
  await expect(sentimentClaim).toBeVisible({ timeout: 10_000 });
  await sentimentClaim.click();
  await expect(runDetail.provenanceDrawer).toBeVisible();
}

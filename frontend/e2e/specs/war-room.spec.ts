import { expect, test } from "@playwright/test";

import { completeStubRun } from "../helpers/run-journey";

test.describe.configure({ mode: "serial" });

test.describe("War Room journey", () => {
  test("stub run completes with claims and stub banner", async ({ page }) => {
    const { runDetail } = await completeStubRun(page, "AAPL");

    await expect(runDetail.stubBanner).toBeVisible();
    await expect(runDetail.agentSteps.first()).toBeVisible({ timeout: 5_000 });
    await expect(runDetail.conviction).not.toHaveText("0%");
    await expect(runDetail.trustClaims.first()).toBeVisible({ timeout: 10_000 });
  });

  test("trust panel opens provenance drawer on claim click", async ({ page }) => {
    const { runDetail } = await completeStubRun(page, "MSFT");

    await runDetail.openProvenanceForFirstClaim();
    await expect(page.getByRole("heading", { name: /Evidence provenance/i })).toBeVisible();
    await expect(page.getByText(/Source span/i).first()).toBeVisible();
  });

  test("completed run shows PM decision card", async ({ page }) => {
    const { runDetail } = await completeStubRun(page, "TSLA");

    await expect(runDetail.pmDecision).toBeVisible();
  });
});

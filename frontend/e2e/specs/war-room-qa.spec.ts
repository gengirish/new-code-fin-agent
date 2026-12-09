/**
 * Phase 3 UI regressions from the 09/12/2026 QA pass: D5 (previous runs),
 * D6 (step timestamps), D14 (conviction band) and D16 (ticker input, links).
 *
 * Self-contained (page.route mocks). Run with E2E_SKIP_PREPARE=1 E2E_SKIP_HEALTH_WAIT=1.
 */
import { expect, test } from "@playwright/test";

import { DECISION_ID, mockApi as mockJournalApi } from "../fixtures/journal-unscored";
import {
  PENDING_RUN_ID,
  RUN_ID,
  STEP_TIMES_IST,
  mockWarRoomApi,
} from "../fixtures/war-room-qa";

// The app registers a Serwist service worker; once active it refetches API calls
// itself and page.route() cannot answer them (intermittent "Failed to fetch").
test.use({ serviceWorkers: "block" });

test.describe("D5 previous runs", () => {
  test("failed runs are hidden by default, shown with short messages on demand", async ({
    page,
  }) => {
    await mockWarRoomApi(page, { role: "admin" });
    await page.goto("/war-room");

    const list = page.getByTestId("previous-runs-list");
    const toggle = page.getByTestId("previous-runs-hide-failed");
    await expect(toggle).toBeChecked();
    await expect(page.getByTestId("previous-run-row")).toHaveCount(20);
    await expect(list).not.toContainText("validation errors for RiskCommitteeOutput");
    await expect(list).not.toContainText("403 Forbidden");
    // D12: the count names every run row and the completed subset.
    await expect(page.getByTestId("previous-runs-count")).toHaveText(
      "28 runs in your org · 20 completed",
    );

    await toggle.uncheck();
    await expect(page.getByTestId("previous-runs-range")).toHaveText("1–20 of 28");
    const errors = page.getByTestId("previous-run-error");
    await expect(errors.filter({ hasText: "Run failed — model output validation" })).toHaveCount(1);
    await expect(errors.filter({ hasText: "Run failed — authorization error" })).toHaveCount(2);
    // Raw text is collapsed behind Details for admins.
    const details = page.getByTestId("previous-run-error-details").first();
    await expect(details.locator("pre")).toBeHidden();
    await details.locator("summary").click();
    await expect(details.locator("pre")).toContainText("RiskCommitteeOutput");
  });

  test("pagination shows 20 per page", async ({ page }) => {
    await mockWarRoomApi(page);
    await page.goto("/war-room");
    await expect(page.getByTestId("previous-runs-range")).toHaveText("1–20 of 25");
    await page.getByTestId("previous-runs-next").click();
    await expect(page.getByTestId("previous-runs-range")).toHaveText("21–25 of 25");
    await expect(page.getByTestId("previous-run-row")).toHaveCount(5);
  });

  test("viewers see the short message but no raw error details", async ({ page }) => {
    await mockWarRoomApi(page, { role: "viewer" });
    await page.goto("/war-room");
    await page.getByTestId("previous-runs-hide-failed").uncheck();
    await expect(page.getByTestId("previous-runs-range")).toHaveText("1–20 of 28");
    await expect(page.getByTestId("previous-run-error").first()).toBeVisible();
    await expect(page.getByTestId("previous-run-error-details")).toHaveCount(0);
  });
});

test("D6: each step shows its own completed_at in IST, in execution order", async ({ page }) => {
  await mockWarRoomApi(page);
  await page.goto(`/war-room/${RUN_ID}`);
  const steps = page.getByTestId("agent-step-item");
  await expect(steps).toHaveCount(4);
  await expect(page.getByTestId("agent-step-time")).toHaveText(STEP_TIMES_IST);
  await expect(steps.first()).toContainText(/fundamentals analyst/i);
  await expect(page.getByTestId("agent-step-time").first()).not.toHaveText("05:30:00");
});

test("D14: conviction and evidence quality read as different scales", async ({ page }) => {
  await mockWarRoomApi(page);
  await page.goto(`/war-room/${RUN_ID}`);
  await expect(page.getByTestId("run-conviction")).toHaveText("68%");
  await expect(page.getByTestId("run-conviction-label")).toHaveText("Moderate conviction");
  await expect(page.getByTestId("confidence-band")).toHaveText("Low evidence quality");
  await expect(page.getByText("confidence band")).toHaveCount(0);
});

test("D14: a pending decision shows '—' and no band anywhere", async ({ page }) => {
  await mockWarRoomApi(page);
  await page.goto(`/war-room/${PENDING_RUN_ID}`);
  await expect(page.getByTestId("run-conviction")).toHaveText("—");
  await expect(page.getByTestId("confidence-band")).toHaveCount(0);
  await expect(page.getByTestId("trust-confidence-band")).toHaveCount(0);
});

test("fallback refs are labelled apart from citations", async ({ page }) => {
  await mockWarRoomApi(page);
  await page.goto(`/war-room/${RUN_ID}`);
  const coverage = page.getByTestId("trust-evidence-coverage");
  await expect(coverage).toContainText("Claims citing evidence: 1/3");
  await expect(coverage).toContainText("1 with a fallback ref");
  await expect(page.getByTestId("trust-claim-refs")).toHaveText([
    "2 evidence refs",
    "1 fallback ref",
    "0 evidence refs",
  ]);
});

test.describe("D16 ticker input", () => {
  test("labelled, required, uppercase, and Run analysis disabled while invalid", async ({
    page,
  }) => {
    await mockWarRoomApi(page);
    await page.goto("/war-room");
    const input = page.getByLabel("Ticker symbol");
    const submit = page.getByTestId("war-room-submit");

    await expect(input).toHaveAttribute("required", "");
    await expect(input).toHaveAttribute("pattern", "^[A-Z0-9.\\-&]{1,20}$");
    await expect(submit).toBeDisabled();

    await input.fill("aapl;");
    await expect(input).toHaveValue("AAPL;");
    await expect(submit).toBeDisabled();
    await expect(page.getByTestId("war-room-ticker-help")).toContainText("letters, digits");

    await input.fill("tatasteel.ns");
    await expect(input).toHaveValue("TATASTEEL.NS");
    await expect(submit).toBeEnabled();
  });

  test("'View War Room run' is a single link, not a button inside a link", async ({ page }) => {
    await mockJournalApi(page);
    await page.goto(`/journal/${DECISION_ID}`);
    const link = page.getByTestId("view-war-room-run");
    await expect(link).toBeVisible();
    expect(await link.evaluate((el) => el.tagName)).toBe("A");
    await expect(link.locator("button")).toHaveCount(0);
    await expect(page.locator("a button")).toHaveCount(0);
  });
});

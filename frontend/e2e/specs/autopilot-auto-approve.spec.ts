/**
 * QA D9 (option a): an autopilot run nobody reviewed is auto-approved after 24 h.
 * The run page, the Journal and the calibration stats must say so, and must never
 * present it as a human review.
 *
 * Self-contained (page.route mocks, layered over the D5/D1 fixtures).
 * Run with E2E_SKIP_PREPARE=1 E2E_SKIP_HEALTH_WAIT=1.
 */
import { expect, test } from "@playwright/test";

import {
  API,
  DECISION_ID,
  calibration,
  detail,
  mockApi as mockJournalApi,
} from "../fixtures/journal-unscored";
import {
  PENDING_RUN_ID,
  RUN_ID,
  mockWarRoomApi,
  pendingRunDetail,
  runDetail,
} from "../fixtures/war-room-qa";

test.use({ serviceWorkers: "block" });

const autoDetail = {
  ...detail,
  decision: { ...detail.decision, finalization_source: "autopilot_auto_approved" },
};

test.describe("D9 auto-approved autopilot runs", () => {
  test("run page states the decision was auto-approved after the wait", async ({ page }) => {
    await mockWarRoomApi(page);
    await page.route(`${API}/api/v1/analysis/runs/${RUN_ID}`, (route) =>
      route.fulfill({
        json: {
          ...runDetail,
          source: "watchlist_autopilot",
          approval: {
            kind: "autopilot_auto_approved",
            hours_waited: 24.3,
            window_hours: 24,
            approved_at: "2026-12-11T02:15:00Z",
          },
        },
      }),
    );
    await page.goto(`/war-room/${RUN_ID}`);
    const banner = page.getByTestId("run-auto-approved-banner");
    await expect(banner).toContainText("Auto-approved after 24.3 h");
    await expect(banner).toContainText("No one reviewed this run");
  });

  test("an autopilot run awaiting review shows when it will be auto-approved", async ({
    page,
  }) => {
    await mockWarRoomApi(page);
    await page.route(`${API}/api/v1/analysis/runs/${PENDING_RUN_ID}`, (route) =>
      route.fulfill({
        json: {
          ...pendingRunDetail,
          source: "watchlist_autopilot",
          review_requested_at: "2026-12-10T01:45:00Z",
          auto_approve_at: "2026-12-11T01:45:00Z",
        },
      }),
    );
    await page.goto(`/war-room/${PENDING_RUN_ID}`);
    await expect(page.getByTestId("run-auto-approve-pending")).toContainText(
      "auto-approved at 11/12/2026 07:15 IST",
    );
  });

  test("journal badges the decision and keeps it out of the hit rate", async ({ page }) => {
    await mockJournalApi(page);
    await page.route(`${API}/api/v1/journal/decisions`, (route) =>
      route.fulfill({ json: { items: [autoDetail], total: 1, limit: 50, offset: 0 } }),
    );
    await page.route(`${API}/api/v1/journal/calibration`, (route) =>
      route.fulfill({
        json: {
          ...calibration,
          auto_approved: {
            hit_rate: 1,
            total_outcomes: 2,
            scored_outcomes: 2,
            correct_outcomes: 2,
          },
        },
      }),
    );
    await page.route(`${API}/api/v1/journal/decisions/${DECISION_ID}`, (route) =>
      route.fulfill({ json: autoDetail }),
    );

    await page.goto("/journal");
    await expect(page.getByTestId("auto-approved-badge")).toHaveText("Auto-approved");
    await expect(page.getByTestId("journal-stats")).toContainText(
      "2 from auto-approved decisions kept out",
    );

    await page.goto(`/journal/${DECISION_ID}`);
    await expect(page.getByTestId("auto-approved-badge")).toHaveText("Auto-approved");
  });

  test("a human-approved decision has no badge", async ({ page }) => {
    await mockJournalApi(page);
    await page.goto("/journal");
    await expect(page.getByTestId("journal-detail-link")).toBeVisible();
    await expect(page.getByTestId("auto-approved-badge")).toHaveCount(0);
  });
});

/**
 * D8 regressions (QA 09/12/2026): /interrupt is fetched once, not polled, and the
 * run page fetches claims and timeline alongside the run instead of after it.
 *
 * Self-contained (page.route mocks). Run against a production build: React
 * StrictMode double-invokes effects only in development.
 */
import { expect, test } from "@playwright/test";

import { API, PENDING_RUN_ID, RUN_ID, mockWarRoomApi } from "../fixtures/war-room-qa";

// The app's service worker re-issues API calls that page.route() cannot answer.
test.use({ serviceWorkers: "block" });

test("HITL panel fetches /interrupt once while awaiting review", async ({ page }) => {
  await mockWarRoomApi(page);
  const calls: string[] = [];
  page.on("request", (r) => {
    if (r.method() === "GET" && r.url().endsWith(`/runs/${PENDING_RUN_ID}/interrupt`))
      calls.push(r.url());
  });
  await page.goto(`/war-room/${PENDING_RUN_ID}`);
  await expect(page.getByText("Capex compresses free cash flow.")).toBeVisible();
  // The panel used to poll every 5 s; wait past two intervals.
  await page.waitForTimeout(11_000);
  expect(calls).toHaveLength(1);
});

test("run page requests claims and timeline without waiting for the run", async ({ page }) => {
  await mockWarRoomApi(page);
  let releaseRun: () => void = () => {};
  const runHeld = new Promise<void>((resolve) => (releaseRun = resolve));
  // Registered after the fixture, so it runs first: hold only the run itself.
  await page.route(`${API}/api/v1/analysis/runs/${RUN_ID}`, async (route) => {
    await runHeld;
    await route.fallback();
  });
  const seen = new Set<string>();
  page.on("request", (r) => {
    const path = new URL(r.url()).pathname;
    if (path.endsWith("/claims")) seen.add("claims");
    if (path.endsWith("/timeline")) seen.add("timeline");
  });
  await page.goto(`/war-room/${RUN_ID}`);
  await expect.poll(() => [...seen].sort()).toEqual(["claims", "timeline"]);
  releaseRun();
  await expect(page.getByTestId("agent-step-item")).toHaveCount(4);
});

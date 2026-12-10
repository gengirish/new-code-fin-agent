/**
 * QA evidence for Phase 3 (D5, D6, D7, D14, D16, fallback refs): screenshot
 * the War Room, a run, the Journal mid-load and the ticker form against the
 * mocked API in e2e/fixtures (no backend needed).
 *
 * Usage (a server must already be running at BASE_URL, built with
 * NEXT_PUBLIC_API_URL=$API_URL and NEXT_PUBLIC_DEV_AUTH_TOKEN set to any value):
 *   BASE_URL=http://localhost:3100 API_URL=http://127.0.0.1:59999 \
 *     OUT_DIR=../docs/qa-demo-2026-12-10/screenshots LABEL=after \
 *     node scripts/qa-phase3-screenshots.ts
 * LABEL=before against a build of the pre-Phase-3 commit gives the "before" set.
 */
import { mkdirSync } from "node:fs";
import path from "node:path";

import { chromium, type Page } from "@playwright/test";

const baseUrl = (process.env.BASE_URL ?? "http://localhost:3100").trim();
const outDir = process.env.OUT_DIR ?? "screenshots";
const label = process.env.LABEL ?? "after";
process.env.NEXT_PUBLIC_API_URL = (process.env.API_URL ?? "http://127.0.0.1:59999").trim();
process.env.PLAYWRIGHT_BASE_URL = baseUrl;

const { PENDING_RUN_ID, RUN_ID, mockWarRoomApi } = await import("../e2e/fixtures/war-room-qa.ts");

mkdirSync(outDir, { recursive: true });

async function shot(page: Page, name: string, target?: string) {
  const file = path.join(outDir, `${name}-${label}.png`);
  // Clip to the element's box rather than locator.screenshot(), which waits for
  // the panel's entrance animation to settle and can time out.
  const box = target ? await page.locator(target).first().boundingBox() : null;
  await page.screenshot({ path: file, fullPage: true, ...(box ? { clip: box } : {}) });
  console.log(file);
}

const browser = await chromium.launch();
// Block the app's service worker: requests it re-issues bypass page.route().
const context = await browser.newContext({
  viewport: { width: 1280, height: 1000 },
  serviceWorkers: "block",
});
try {
  const page = await context.newPage();
  await mockWarRoomApi(page, { role: "admin" });

  // D5 + D12: previous runs (raw errors before; hidden by default after).
  // Each view reloads until its data is on screen instead of giving up.
  async function until(load: () => Promise<void>, ready: () => Promise<unknown>) {
    for (let attempt = 0; ; attempt++) {
      await load();
      try {
        await ready();
        return;
      } catch (err) {
        console.error(`retry ${attempt + 1}: ${page.url()}`);
        if (attempt >= 5) throw err;
      }
    }
  }
  const quick = { timeout: 6000 };
  await until(
    () => page.goto(`${baseUrl}/war-room`).then(() => undefined),
    () => page.getByTestId("previous-run-row").first().waitFor(quick),
  );
  await page.waitForTimeout(800);
  await shot(page, "d5-previous-runs", '[data-testid="previous-runs-list"]');
  if (await page.getByTestId("previous-runs-hide-failed").count()) {
    await until(
      async () => {
        await page.goto(`${baseUrl}/war-room`);
        await page.getByTestId("previous-runs-hide-failed").uncheck(quick);
      },
      () => page.getByTestId("previous-run-error-details").first().waitFor(quick),
    );
    await page.getByTestId("previous-run-error-details").first().locator("summary").click();
    await page.waitForTimeout(500);
    await shot(page, "d5-previous-runs-failed-shown", '[data-testid="previous-runs-list"]');
  }

  // D16: empty ticker form.
  await shot(page, "d16-ticker-form-empty", "form");

  // D6 + D14 + fallback refs: completed run.
  await until(
    () => page.goto(`${baseUrl}/war-room/${RUN_ID}`).then(() => undefined),
    async () => {
      await page.getByTestId("agent-step-item").first().waitFor(quick);
      await page.getByTestId("trust-claim-item").first().waitFor(quick);
    },
  );
  await page.waitForTimeout(800);
  await shot(page, "d6-d14-run-completed");

  // D14: pending run (no PM conviction yet).
  await until(
    () => page.goto(`${baseUrl}/war-room/${PENDING_RUN_ID}`).then(() => undefined),
    () => page.getByTestId("agent-step-item").first().waitFor(quick),
  );
  await page.waitForTimeout(800);
  await shot(page, "d14-run-pending");

  // D7: journal while decisions are still loading.
  const held = await context.newPage();
  await held.route(`${process.env.NEXT_PUBLIC_API_URL}/**`, () => {
    /* never answer: keep the page in its loading state */
  });
  await held.goto(`${baseUrl}/journal`);
  await held.getByTestId("journal-decision-log").waitFor();
  await held.waitForTimeout(1500);
  await shot(held, "d7-journal-loading");
} finally {
  await browser.close();
}

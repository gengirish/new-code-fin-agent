/**
 * QA evidence for D1/D13: screenshot the journal list and decision detail
 * against the mocked TATASTEEL payload (no backend needed).
 *
 * Usage (a dev server must already be running at BASE_URL with
 * NEXT_PUBLIC_API_URL=$API_URL and NEXT_PUBLIC_E2E_BYPASS_CLERK=1):
 *   BASE_URL=http://localhost:3100 API_URL=http://127.0.0.1:59999 \
 *     OUT_DIR=../docs/qa-demo-2026-12-10/screenshots LABEL=after \
 *     node scripts/qa-journal-screenshots.ts
 */
import { mkdirSync } from "node:fs";
import path from "node:path";

import { chromium } from "@playwright/test";

const baseUrl = (process.env.BASE_URL ?? "http://localhost:3100").trim();
const outDir = process.env.OUT_DIR ?? "screenshots";
const label = process.env.LABEL ?? "after";
process.env.NEXT_PUBLIC_API_URL = (process.env.API_URL ?? "http://127.0.0.1:59999").trim();

const { DECISION_ID, mockApi } = await import("../e2e/fixtures/journal-unscored.ts");

mkdirSync(outDir, { recursive: true });
const browser = await chromium.launch();
try {
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  await mockApi(page);
  for (const [name, url, ready] of [
    ["journal", "/journal", "journal-stats"],
    ["decision-detail", `/journal/${DECISION_ID}`, "decision-detail"],
  ] as const) {
    await page.goto(`${baseUrl}${url}`);
    await page.getByTestId(ready).waitFor();
    await page.waitForLoadState("networkidle");
    const file = path.join(outDir, `d1-${name}-${label}.png`);
    await page.screenshot({ path: file, fullPage: true });
    console.log(file);
  }
} finally {
  await browser.close();
}

/**
 * D4 UI regression (QA 09/12/2026): the journal shows the full bull and bear
 * cases as two paragraphs, never the composite cut mid-word
 * ("…creates a favorabl Bear case: …unjustified by discl").
 *
 * Self-contained (page.route mocks). Run with E2E_SKIP_PREPARE=1 E2E_SKIP_HEALTH_WAIT=1.
 */
import { expect, test } from "@playwright/test";

import { BEAR_CASE, BULL_CASE, DECISION_ID, mockApi } from "../fixtures/journal-unscored";

// The app registers a Serwist service worker; once active it refetches API calls
// itself and page.route() cannot answer them (intermittent "Failed to fetch").
test.use({ serviceWorkers: "block" });

test("decision detail renders full bull and bear cases as separate paragraphs", async ({
  page,
}) => {
  await mockApi(page);
  await page.goto(`/journal/${DECISION_ID}`);

  const bull = page.getByTestId("thesis-bull-case");
  const bear = page.getByTestId("thesis-bear-case");
  await expect(bull).toContainText("Bull case");
  await expect(bull).toContainText(BULL_CASE);
  await expect(bear).toContainText("Bear case");
  await expect(bear).toContainText(BEAR_CASE);
  // The cut composite string itself is never rendered in the thesis panel.
  const panel = bull.locator("..");
  await expect(panel).not.toContainText("Bull case: Steel");
  await expect(panel).not.toContainText(/favorabl(?!e)/);
});

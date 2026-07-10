import { expect, test } from "@playwright/test";

import {
  createIngestionRun,
  listIngestionEvidence,
  waitForIngestionRun,
} from "../helpers/api-client";

test.describe.configure({ mode: "serial" });

test.describe("Ingestion API", () => {
  test("creates run with social source and persists social evidence", async ({ request }) => {
    const { runId, status } = await createIngestionRun(request, "AAPL", [
      "yahoo_finance",
      "sec_edgar",
      "news",
      "social",
    ]);
    expect(status).toBe(202);

    const run = await waitForIngestionRun(request, runId, 120_000);
    expect(run.status).toMatch(/completed|partial/);
    expect(run.stats.inserted?.evidence ?? 0).toBeGreaterThan(0);

    const evidence = await listIngestionEvidence(request, runId);
    expect(evidence.length).toBeGreaterThan(0);

    const socialRows = evidence.filter((row) => row.source_type === "social");
    expect(socialRows.length).toBeGreaterThan(0);
    expect(socialRows.some((row) => row.source_ref.includes("reddit"))).toBeTruthy();
    expect(socialRows.some((row) => row.source_ref.includes("stocktwits"))).toBeTruthy();
    for (const row of socialRows) {
      expect(row.span).toBeTruthy();
      expect(row.content).toBeTruthy();
    }
  });

  test("rejects viewer token for ingestion create", async ({ request }) => {
    const viewerToken = process.env.E2E_VIEWER_AUTH_TOKEN;
    test.skip(!viewerToken, "E2E_VIEWER_AUTH_TOKEN not configured");

    const apiUrl = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
    const response = await request.post(`${apiUrl}/api/v1/ingestion/runs`, {
      headers: {
        Authorization: `Bearer ${viewerToken}`,
        Accept: "application/json",
        "Content-Type": "application/json",
      },
      data: { ticker: "AAPL", sources: ["social"] },
    });
    expect(response.status()).toBe(403);
  });
});

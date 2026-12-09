import { expect, test } from "@playwright/test";

import { downloadReportBytes } from "../helpers/api-client";
import { apiBaseUrl, devAuthToken } from "../helpers/env";
import { completeStubRun } from "../helpers/run-journey";

test.describe.configure({ mode: "serial" });

test.describe("War Room PDF reports", () => {
  test("generate PDF report shows download and email actions", async ({ page }) => {
    const ticker = `PD${Date.now().toString().slice(-4)}`;
    const { runDetail } = await completeStubRun(page, ticker);

    await expect(runDetail.generateReportButton).toHaveText(/Generate PDF/i);
    await expect(runDetail.page.getByText(/cited PDF report/i)).toBeVisible();

    const reportResponse = page.waitForResponse(
      (res) =>
        res.url().includes("/api/v1/reports/") &&
        res.request().method() === "POST" &&
        res.ok(),
    );
    await runDetail.generateReportButton.click();
    const response = await reportResponse;
    const body = (await response.json()) as { format: string; download_url: string };
    expect(body.format).toBe("pdf");
    expect(body.download_url).toMatch(/\/api\/v1\/reports\/[^/]+\/download$/);

    await expect(runDetail.generateReportButton).toHaveText(/Report ready/i);
    await expect(runDetail.downloadReportLink).toHaveText(/Download PDF/i);
    await expect(runDetail.sendReportButton).toHaveText(/Email PDF/i);
  });

  test("download PDF returns application/pdf from API", async ({ page }) => {
    const ticker = `DL${Date.now().toString().slice(-4)}`;
    const { runDetail } = await completeStubRun(page, ticker);
    await runDetail.generateReport();

    const downloadResponse = page.waitForResponse(
      (res) => res.url().includes("/download") && res.request().method() === "GET" && res.ok(),
    );
    await runDetail.downloadReportLink.click();
    const response = await downloadResponse;
    expect(response.headers()["content-type"]).toContain("application/pdf");

    // The bytes are asserted through the request context rather than
    // response.body(): the in-page fetch is consumed into a blob for the browser
    // download, and Playwright cannot reliably hand back that body (it returns
    // empty). Re-fetching the same URL proves the payload is a real PDF.
    const bytes = await downloadReportBytes(page.request, response.url());
    expect(bytes.byteLength).toBeGreaterThan(100);
    expect(bytes.subarray(0, 4).toString()).toBe("%PDF");
  });

  test("email PDF queues delivery with provider feedback", async ({ page }) => {
    const ticker = `EM${Date.now().toString().slice(-4)}`;
    const { runDetail } = await completeStubRun(page, ticker);
    await runDetail.generateReport();

    const sendResponse = page.waitForResponse(
      (res) =>
        res.url().includes("/api/v1/reports/") &&
        res.url().includes("/send") &&
        res.request().method() === "POST" &&
        res.ok(),
    );
    await runDetail.sendReportButton.click();
    const response = await sendResponse;
    const body = (await response.json()) as { status: string; email: string; provider?: string };
    expect(body.status).toBe("queued");
    expect(body.email).toContain("@");

    await expect(runDetail.reportEmailStatus).toBeVisible();
    await expect(runDetail.reportEmailStatus).toContainText(/queued|AgentMail|webhook|not configured/i);
  });

  test("research record PDF downloads with the same hash as the JSON record", async ({ page }) => {
    const ticker = `RR${Date.now().toString().slice(-4)}`;
    const { runDetail } = await completeStubRun(page, ticker);

    const pdfResponse = page.waitForResponse(
      (res) =>
        res.url().includes("/research-record.pdf") && res.request().method() === "GET" && res.ok(),
    );
    await runDetail.downloadResearchRecordButton.click();
    const response = await pdfResponse;
    expect(response.headers()["content-type"]).toContain("application/pdf");
    const sha = response.headers()["x-content-sha256"];
    expect(sha).toMatch(/^[0-9a-f]{64}$/);
    // The browser could read the header cross-origin, so the hash is shown on the page.
    await expect(runDetail.researchRecordSha).toContainText(sha.slice(0, 16));

    const bytes = await downloadReportBytes(page.request, response.url());
    expect(bytes.subarray(0, 4).toString()).toBe("%PDF");

    const runId = response.url().split("/runs/")[1].split("/")[0];
    const json = await page.request.get(
      `${apiBaseUrl()}/api/v1/compliance/runs/${runId}/research-record`,
      { headers: { Authorization: `Bearer ${devAuthToken()}` } },
    );
    expect(json.ok()).toBeTruthy();
    expect(((await json.json()) as { content_sha256: string }).content_sha256).toBe(sha);
  });
});

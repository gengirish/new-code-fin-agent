import { expect, test } from "@playwright/test";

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
    const bytes = await response.body();
    expect(bytes.byteLength).toBeGreaterThan(100);
    expect(Buffer.from(bytes).subarray(0, 4).toString()).toBe("%PDF");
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
});

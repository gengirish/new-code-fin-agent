import { expect, test } from "@playwright/test";

import {
  createAnalysisRun,
  downloadReport,
  generateReport,
  getAuditLog,
  sendReportEmail,
  waitForAnalysisRun,
} from "../helpers/api-client";
import { adminAuthToken } from "../helpers/env";

test.describe.configure({ mode: "serial" });

test.describe("Reports API", () => {
  test("generates PDF report for completed analysis run", async ({ request }) => {
    const ticker = `RA${Date.now().toString().slice(-4)}`;
    const { runId, status } = await createAnalysisRun(request, ticker);
    expect(status).toBe(202);

    const run = await waitForAnalysisRun(request, runId, 120_000);
    expect(run.status).toBe("completed");

    const report = await generateReport(request, runId, { format: "pdf" });
    expect(report.format).toBe("pdf");
    expect(report.download_url).toMatch(/\/api\/v1\/reports\/[^/]+\/download$/);

    const downloaded = await downloadReport(request, report.id);
    expect(downloaded.status).toBe(200);
    expect(downloaded.contentType).toContain("application/pdf");
    expect(downloaded.body.subarray(0, 4).toString()).toBe("%PDF");
  });

  test("send report email accepts analyst request", async ({ request }) => {
    const ticker = `SE${Date.now().toString().slice(-4)}`;
    const { runId } = await createAnalysisRun(request, ticker);
    const run = await waitForAnalysisRun(request, runId, 120_000);
    expect(run.status).toBe("completed");

    const report = await generateReport(request, runId, { format: "pdf" });
    const queued = await sendReportEmail(request, report.id);
    expect(queued.status).toBe("queued");
    expect(queued.email).toContain("@");
    expect(["agentmail", "webhook", "stub"]).toContain(queued.provider ?? "stub");
  });

  test("report generation records audit log entry for admin", async ({ request }) => {
    const adminToken = adminAuthToken();
    test.skip(!adminToken, "E2E_ADMIN_AUTH_TOKEN not configured");

    const ticker = `AU${Date.now().toString().slice(-4)}`;
    const { runId } = await createAnalysisRun(request, ticker);
    await waitForAnalysisRun(request, runId, 120_000);
    const report = await generateReport(request, runId, { format: "pdf" });

    const entries = await getAuditLog(request, { limit: 50, token: adminToken });
    const reportEvents = entries.filter(
      (entry) =>
        entry.action === "report_generated" &&
        (entry.resource_id === report.id ||
          String(entry.metadata?.run_id ?? "") === runId),
    );
    expect(reportEvents.length).toBeGreaterThan(0);
  });

  test("viewer cannot generate reports", async ({ request }) => {
    const viewerToken = process.env.E2E_VIEWER_AUTH_TOKEN;
    test.skip(!viewerToken, "E2E_VIEWER_AUTH_TOKEN not configured");

    const ticker = `VR${Date.now().toString().slice(-4)}`;
    const { runId } = await createAnalysisRun(request, ticker);
    await waitForAnalysisRun(request, runId, 120_000);

    const apiUrl = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
    const response = await request.post(`${apiUrl}/api/v1/reports/${runId}`, {
      headers: {
        Authorization: `Bearer ${viewerToken}`,
        Accept: "application/json",
        "Content-Type": "application/json",
      },
      data: { format: "pdf" },
    });
    expect(response.status()).toBe(403);
  });
});

import { expect, test } from "@playwright/test";

import { getAuditLog } from "../helpers/api-client";
import { adminAuthToken, apiBaseUrl } from "../helpers/env";

test.describe("Settings audit trail", () => {
  test("analyst cannot access admin audit log API", async ({ request }) => {
    const apiUrl = apiBaseUrl();
    const analystToken = process.env.E2E_DEV_AUTH_TOKEN ?? process.env.NEXT_PUBLIC_DEV_AUTH_TOKEN;
    test.skip(!analystToken, "E2E_DEV_AUTH_TOKEN not configured");

    const response = await request.get(`${apiUrl}/api/v1/admin/audit-log?limit=10`, {
      headers: {
        Authorization: `Bearer ${analystToken}`,
        Accept: "application/json",
      },
    });
    expect(response.status()).toBe(403);
  });

  test("admin can list audit log entries", async ({ request }) => {
    const token = adminAuthToken();
    test.skip(!token, "E2E_ADMIN_AUTH_TOKEN not configured");

    const entries = await getAuditLog(request, { limit: 10, token });
    expect(Array.isArray(entries)).toBeTruthy();
  });
});

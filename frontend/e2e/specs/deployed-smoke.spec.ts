import { expect, test } from "@playwright/test";

import { DEPLOYED_API_URL } from "../helpers/env";

test.describe("Deployed public smoke", () => {
  test("landing page loads and shows live API health", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByText(/INTERNAL_SERVER_ERROR/i)).not.toBeVisible();
    await expect(
      page.getByRole("heading", { name: "Defensible theses your IC can actually ship" }),
    ).toBeVisible();
    await expect(page.getByTestId("api-health-panel")).toBeVisible();
    await expect(page.getByTestId("api-health-panel")).toContainText("API");
    await expect(page.getByTestId("api-health-panel")).toContainText("ok");
    await expect(page.getByTestId("api-health-panel")).toContainText("Database");
    await expect(page.getByTestId("api-health-panel")).toContainText("up");
    await expect(page.getByTestId("api-health-panel")).toContainText("Redis");
  });

  test("pricing page is public and shows tiers", async ({ page }) => {
    await page.goto("/pricing");
    await expect(page.getByRole("heading", { name: "Pricing" })).toBeVisible();
    await expect(page.getByTestId("pricing-tiers")).toBeVisible();
    await expect(page.getByRole("heading", { name: "Pro" })).toBeVisible();
  });

  test("compliance disclaimer on marketing pages", async ({ page }) => {
    const disclaimer = /not investment advice/i;
    for (const path of ["/", "/pricing"]) {
      await page.goto(path);
      await expect(page.getByTestId("compliance-disclaimer")).toBeVisible();
      await expect(page.getByTestId("compliance-disclaimer")).toHaveText(disclaimer);
    }
  });

  test("protected routes require auth when Clerk is configured", async ({ page }) => {
    await page.goto("/war-room");
    await expect(page.getByText(/INTERNAL_SERVER_ERROR/i)).not.toBeVisible();

    const url = page.url();
    if (/\/sign-in/.test(url)) {
      await expect(page).toHaveURL(/\/sign-in/);
      return;
    }

    // Clerk not configured — route is reachable; product shell still renders.
    await expect(page.getByRole("heading", { name: "War Room" })).toBeVisible();
  });

  test("marketing primary CTA links to war room", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByRole("link", { name: "Launch War Room" })).toBeVisible();
    const href = await page.getByRole("link", { name: "Launch War Room" }).getAttribute("href");
    expect(href).toBe("/war-room");
  });
});

test.describe("Deployed API smoke", () => {
  test("health endpoint returns ok with db and redis up", async ({ request }) => {
    const response = await request.get(`${DEPLOYED_API_URL}/api/v1/health`);
    expect(response.ok()).toBeTruthy();
    const body = (await response.json()) as { status: string; db: string; redis: string };
    expect(body.status).toBe("ok");
    expect(body.db).toBe("up");
    expect(body.redis).toBe("up");
  });

  test("protected ingestion endpoint requires auth", async ({ request }) => {
    const response = await request.post(`${DEPLOYED_API_URL}/api/v1/ingestion/runs`, {
      data: { ticker: "AAPL", sources: ["social"] },
    });
    expect(response.status()).toBe(401);
  });

  test("protected analysis endpoint requires auth", async ({ request }) => {
    const response = await request.post(`${DEPLOYED_API_URL}/api/v1/analysis/runs`, {
      data: { ticker: "AAPL" },
    });
    expect(response.status()).toBe(401);
  });

  test("protected reports endpoint requires auth", async ({ request }) => {
    const response = await request.post(`${DEPLOYED_API_URL}/api/v1/reports/00000000-0000-4000-8000-000000000001`, {
      data: { format: "pdf" },
    });
    expect(response.status()).toBe(401);
  });
});

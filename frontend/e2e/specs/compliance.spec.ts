import { expect, test } from "@playwright/test";

const disclaimer = /not investment advice/i;

test.describe("Compliance disclaimers", () => {
  test("sidebar disclaimer visible on home", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByTestId("compliance-disclaimer")).toBeVisible();
    await expect(page.getByTestId("compliance-disclaimer")).toHaveText(disclaimer);
  });

  test("sidebar disclaimer visible on war room", async ({ page }) => {
    await page.goto("/war-room");
    await expect(page.getByTestId("compliance-disclaimer")).toBeVisible();
    await expect(page.getByTestId("compliance-disclaimer")).toHaveText(disclaimer);
  });

  test("sidebar disclaimer visible on settings", async ({ page }) => {
    await page.goto("/settings");
    await expect(page.getByTestId("compliance-disclaimer")).toBeVisible();
    await expect(page.getByTestId("compliance-disclaimer")).toHaveText(disclaimer);
  });

  test("sidebar disclaimer visible on watchlists and alerts", async ({ page }) => {
    for (const path of ["/watchlists", "/alerts", "/journal", "/pricing"]) {
      await page.goto(path);
      await expect(page.getByTestId("compliance-disclaimer")).toBeVisible();
      await expect(page.getByTestId("compliance-disclaimer")).toHaveText(disclaimer);
    }
  });
});

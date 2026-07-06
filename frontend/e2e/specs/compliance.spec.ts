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

  test("sidebar disclaimer visible on journal", async ({ page }) => {
    await page.goto("/journal");
    await expect(page.getByTestId("compliance-disclaimer")).toBeVisible();
    await expect(page.getByTestId("compliance-disclaimer")).toHaveText(disclaimer);
  });
});

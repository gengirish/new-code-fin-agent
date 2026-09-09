import { expect, test, type Page } from "@playwright/test";

const THEME_KEY = "quorum-theme";

const ROUTES = ["/", "/war-room", "/journal", "/watchlists", "/alerts", "/settings"] as const;

function resolvedTheme(page: Page) {
  return page.evaluate(() => document.documentElement.getAttribute("data-color-theme"));
}

/** WCAG 2.1 relative-luminance contrast ratio, measured on rendered token values. */
async function tokenContrast(page: Page, fgToken: string, bgToken: string) {
  return page.evaluate(
    ([fg, bg]) => {
      const styles = getComputedStyle(document.documentElement);
      const canvas = document.createElement("canvas").getContext("2d", {
        willReadFrequently: true,
      })!;
      const toRgb = (token: string) => {
        canvas.fillStyle = `hsl(${styles.getPropertyValue(token).trim()})`;
        canvas.fillRect(0, 0, 1, 1);
        const d = canvas.getImageData(0, 0, 1, 1).data;
        return [d[0], d[1], d[2]] as const;
      };
      const luminance = (rgb: readonly [number, number, number]) => {
        const channel = (v: number) => {
          const x = v / 255;
          return x <= 0.03928 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4);
        };
        return 0.2126 * channel(rgb[0]) + 0.7152 * channel(rgb[1]) + 0.0722 * channel(rgb[2]);
      };
      const [hi, lo] = [luminance(toRgb(fg)), luminance(toRgb(bg))].sort((a, b) => b - a);
      return (hi + 0.05) / (lo + 0.05);
    },
    [fgToken, bgToken],
  );
}

test.describe("Theme", () => {
  test("defaults to the OS preference when nothing is stored", async ({ browser }) => {
    for (const scheme of ["light", "dark"] as const) {
      const context = await browser.newContext({ colorScheme: scheme });
      const page = await context.newPage();
      await page.goto("/");
      expect(await resolvedTheme(page)).toBe(scheme);
      await context.close();
    }
  });

  test("a stored preference overrides the OS and survives navigation", async ({ browser }) => {
    // Opposite of the stored preference, to prove the override actually wins.
    const context = await browser.newContext({ colorScheme: "dark" });
    await context.addInitScript(
      ([key, value]) => localStorage.setItem(key, value),
      [THEME_KEY, "light"] as const,
    );
    const page = await context.newPage();

    for (const route of ROUTES) {
      await page.goto(route);
      expect(await resolvedTheme(page), `theme on ${route}`).toBe("light");
    }
    await context.close();
  });

  test("the theme resolves before first paint", async ({ browser }) => {
    const context = await browser.newContext({ colorScheme: "dark" });
    await context.addInitScript(
      ([key, value]) => localStorage.setItem(key, value),
      [THEME_KEY, "light"] as const,
    );
    const page = await context.newPage();

    // domcontentloaded, not networkidle: React has not hydrated yet, so a
    // correct value here can only have come from the inline head script.
    await page.goto("/", { waitUntil: "domcontentloaded" });
    expect(await resolvedTheme(page)).toBe("light");
    await context.close();
  });

  test("the sidebar toggle switches and persists the theme", async ({ page }) => {
    await page.goto("/");
    const toggle = page.getByTestId("theme-toggle");
    await expect(toggle).toBeVisible();

    await toggle.getByTestId("theme-option-light").click();
    await expect.poll(() => resolvedTheme(page)).toBe("light");

    await toggle.getByTestId("theme-option-dark").click();
    await expect.poll(() => resolvedTheme(page)).toBe("dark");

    await page.reload();
    expect(await resolvedTheme(page)).toBe("dark");
    await expect(toggle.getByTestId("theme-option-dark")).toHaveAttribute("aria-checked", "true");
  });

  test("settings exposes an equivalent appearance control", async ({ page }) => {
    await page.goto("/settings");
    const control = page.getByTestId("theme-preference-control");
    await expect(control).toBeVisible();

    await control.getByTestId("theme-preference-light").click();
    await expect.poll(() => resolvedTheme(page)).toBe("light");

    // "System" hands control back to the OS; Playwright's default is light.
    await control.getByTestId("theme-preference-system").click();
    await expect.poll(() => resolvedTheme(page)).toBe("light");
    await expect(page.locator("html")).toHaveAttribute("data-color-theme-preference", "system");
  });

  test("text tokens meet WCAG AA in both themes", async ({ browser }) => {
    // Normal-size text needs 4.5:1. These are the pairs the UI actually renders.
    const pairs: [string, string][] = [
      ["--foreground", "--background"],
      ["--muted-foreground", "--background"],
      ["--muted-foreground", "--surface"],
      ["--accent", "--surface"],
      ["--accent-foreground", "--accent"],
      ["--bull", "--surface"],
      ["--bear", "--surface"],
      ["--success", "--surface"],
      ["--destructive", "--surface"],
      ["--warning", "--surface"],
    ];

    for (const theme of ["light", "dark"] as const) {
      const context = await browser.newContext();
      await context.addInitScript(
        ([key, value]) => localStorage.setItem(key, value),
        [THEME_KEY, theme] as const,
      );
      const page = await context.newPage();
      await page.goto("/");

      for (const [fg, bg] of pairs) {
        const ratio = await tokenContrast(page, fg, bg);
        expect(ratio, `${theme}: ${fg} on ${bg} is ${ratio.toFixed(2)}:1`).toBeGreaterThanOrEqual(
          4.5,
        );
      }
      await context.close();
    }
  });
});

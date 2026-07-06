import type { Page } from "@playwright/test";

export const NAV_ROUTES = [
  { label: "Overview", path: "/", heading: "Defensible theses your IC can actually ship" },
  { label: "War Room", path: "/war-room", heading: "War Room" },
  { label: "Journal", path: "/journal", heading: "Journal" },
  { label: "Watchlists", path: "/watchlists", heading: "Watchlists" },
  { label: "Alerts", path: "/alerts", heading: "Alerts" },
  { label: "Settings", path: "/settings", heading: "Settings" },
] as const;

export async function navigateViaSidebar(page: Page, label: string) {
  await page.getByRole("link", { name: label, exact: true }).click();
}

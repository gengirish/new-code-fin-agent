import { defineConfig, devices } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

const E2E_ENV_PATH = path.join(__dirname, "..", ".env.e2e.local");

if (fs.existsSync(E2E_ENV_PATH)) {
  const lines = fs.readFileSync(E2E_ENV_PATH, "utf8").split("\n");
  for (const line of lines) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith("#")) {
      continue;
    }
    const eq = trimmed.indexOf("=");
    if (eq === -1) {
      continue;
    }
    const key = trimmed.slice(0, eq);
    const value = trimmed.slice(eq + 1);
    if (!process.env[key]) {
      process.env[key] = value;
    }
  }
}

const apiUrl = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
const authToken = process.env.E2E_DEV_AUTH_TOKEN ?? process.env.NEXT_PUBLIC_DEV_AUTH_TOKEN ?? "";

export default defineConfig({
  testDir: "./specs",
  fullyParallel: false,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  workers: 1,
  reporter: process.env.CI ? [["github"], ["html", { open: "never" }]] : [["list"], ["html"]],
  timeout: 120_000,
  expect: { timeout: 15_000 },
  globalSetup: require.resolve("./global-setup"),
  use: {
    baseURL: process.env.PLAYWRIGHT_BASE_URL ?? "http://localhost:3000",
    trace: "on-first-retry",
    screenshot: "only-on-failure",
    video: "retain-on-failure",
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"] },
    },
  ],
  webServer: {
    command: process.env.CI ? "npm run build && npm run start" : "npm run dev",
    cwd: path.join(__dirname, ".."),
    url: "http://localhost:3000",
    reuseExistingServer: !process.env.CI,
    timeout: 180_000,
    env: {
      ...process.env,
      NEXT_PUBLIC_API_URL: apiUrl,
      NEXT_PUBLIC_DEV_AUTH_TOKEN: authToken,
      NEXT_PUBLIC_E2E_BYPASS_CLERK: "1",
    },
  },
});

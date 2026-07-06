import { execSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";

const REPO_ROOT = path.resolve(__dirname, "../..");
const E2E_ENV_PATH = path.join(REPO_ROOT, "frontend", ".env.e2e.local");
const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
const HEALTH_URL = `${API_URL}/api/v1/health`;

function loadE2eEnv(): void {
  if (!fs.existsSync(E2E_ENV_PATH)) {
    return;
  }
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

async function waitForHealth(timeoutMs = 90_000): Promise<void> {
  const started = Date.now();
  let lastError = "unknown";

  while (Date.now() - started < timeoutMs) {
    try {
      const res = await fetch(HEALTH_URL);
      if (res.ok) {
        const body = (await res.json()) as { status?: string };
        if (body.status === "ok") {
          return;
        }
        lastError = `health status=${body.status ?? "missing"}`;
      } else {
        lastError = `HTTP ${res.status}`;
      }
    } catch (err) {
      lastError = err instanceof Error ? err.message : String(err);
    }
    await new Promise((resolve) => setTimeout(resolve, 2_000));
  }

  throw new Error(`API not healthy at ${HEALTH_URL} after ${timeoutMs}ms (${lastError})`);
}

export default async function globalSetup(): Promise<void> {
  if (process.env.E2E_SKIP_PREPARE !== "1") {
    execSync("python scripts/e2e_prepare.py --write-env", {
      cwd: REPO_ROOT,
      stdio: "inherit",
      env: {
        ...process.env,
        APP_ENV: "development",
      },
    });
  }

  loadE2eEnv();

  if (process.env.E2E_SKIP_HEALTH_WAIT !== "1") {
    await waitForHealth();
  }
}

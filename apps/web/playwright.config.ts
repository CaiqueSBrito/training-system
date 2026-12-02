import path from "node:path";
import { fileURLToPath } from "node:url";
import { defineConfig, devices } from "@playwright/test";

const here = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(here, "..", "..");
const apiPort = process.env.E2E_API_PORT ?? "18000";
const webPort = process.env.E2E_WEB_PORT ?? "3100";

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 30_000,
  expect: {
    timeout: 5_000,
  },
  reporter: [["list"]],
  use: {
    baseURL: `http://localhost:${webPort}`,
    actionTimeout: 5_000,
    trace: "retain-on-failure",
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"] },
    },
  ],
  webServer: [
    {
      command: `uv run --package training-api python "${path.join(here, "e2e", "run_e2e_api.py")}"`,
      cwd: repoRoot,
      url: `http://127.0.0.1:${apiPort}/openapi.json`,
      reuseExistingServer: false,
      timeout: 60_000,
      env: {
        ...process.env,
        E2E_API_PORT: apiPort,
        API_CSRF_SECRET: process.env.API_CSRF_SECRET || "segredo-csrf-e2e-descartavel-t030-com-32-bytes",
      },
    },
    {
      command: `npx next start --hostname localhost --port ${webPort}`,
      cwd: here,
      port: Number(webPort),
      reuseExistingServer: false,
      timeout: 60_000,
      env: {
        ...process.env,
        TRAINING_API_ORIGIN: `http://127.0.0.1:${apiPort}`,
        TRAINING_PUBLIC_ORIGIN: `http://localhost:${webPort}`,
      },
    },
  ],
});

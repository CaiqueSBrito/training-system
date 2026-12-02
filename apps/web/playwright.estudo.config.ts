import path from "node:path";
import { fileURLToPath } from "node:url";
import { defineConfig, devices } from "@playwright/test";

const here = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(here, "..", "..");
const apiPort = process.env.E2E_ESTUDO_API_PORT ?? "18001";
const webPort = process.env.E2E_ESTUDO_WEB_PORT ?? "3101";

export default defineConfig({
  testDir: "./e2e-estudo",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 180_000,
  expect: {
    timeout: 15_000,
  },
  reporter: [["list"]],
  use: {
    baseURL: `http://localhost:${webPort}`,
    actionTimeout: 10_000,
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
      command: `uv run --package training-api python "${path.join(here, "e2e-estudo", "run_e2e_estudo.py")}"`,
      cwd: repoRoot,
      url: `http://127.0.0.1:${apiPort}/openapi.json`,
      reuseExistingServer: false,
      timeout: 90_000,
      env: {
        ...process.env,
        E2E_API_PORT: apiPort,
      },
    },
    {
      command: `npx next dev --hostname localhost --port ${webPort}`,
      cwd: here,
      port: Number(webPort),
      reuseExistingServer: false,
      timeout: 60_000,
      env: {
        ...process.env,
        TRAINING_API_ORIGIN: `http://127.0.0.1:${apiPort}`,
      },
    },
  ],
});

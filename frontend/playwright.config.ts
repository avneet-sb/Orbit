import { defineConfig, devices } from "@playwright/test";

const externalBaseUrl = process.env.PLAYWRIGHT_BASE_URL;
const frontendPort = process.env.PLAYWRIGHT_FRONTEND_PORT ?? "13000";
const apiPort = process.env.PLAYWRIGHT_API_PORT ?? "18000";
const baseURL = externalBaseUrl ?? `http://127.0.0.1:${frontendPort}`;
const apiURL = process.env.PLAYWRIGHT_API_URL ?? `http://127.0.0.1:${apiPort}`;

export default defineConfig({
  testDir: "./tests",
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  timeout: 45_000,
  expect: {
    timeout: 10_000,
  },
  reporter: [["list"], ["html", { open: "never" }]],
  use: {
    baseURL,
    trace: "on-first-retry",
    screenshot: "only-on-failure",
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"] },
    },
  ],
  webServer: externalBaseUrl
    ? undefined
    : [
        {
          command: `../backend/.venv/bin/python tests/e2e_backend.py`,
          url: `${apiURL}/api/health`,
          reuseExistingServer: !process.env.CI,
          timeout: 60_000,
          env: {
            ...process.env,
            PLAYWRIGHT_API_PORT: apiPort,
          },
        },
        {
          command: `npx next dev -p ${frontendPort} --hostname 127.0.0.1`,
          url: `${baseURL}/developer/login`,
          reuseExistingServer: !process.env.CI,
          timeout: 90_000,
          env: {
            ...process.env,
            NEXT_PUBLIC_API_BASE_URL: apiURL,
          },
        },
      ],
});

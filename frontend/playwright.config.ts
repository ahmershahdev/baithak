import { defineConfig, devices } from "@playwright/test";

// The backend comes from `docker compose --profile e2e up backend-e2e` (or the CI job): an empty
// database on every start. The web app is the production build (its CSP included), served by
// `vite preview` on its own port, which proxies to the backend like the dev server does.
const PORT = Number(process.env.E2E_WEB_PORT ?? "5174");
const BACKEND = process.env.E2E_BACKEND_URL ?? "http://127.0.0.1:8001";

export default defineConfig({
  testDir: "./e2e",
  timeout: 90_000,
  expect: { timeout: 15_000 },
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  // Each test drives two or three browsers against one backend; more at once starves a laptop.
  workers: process.env.CI ? 2 : 1,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: `http://localhost:${String(PORT)}`,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: {
    command: `npx vite build && npx vite preview --port ${String(PORT)} --strictPort`,
    url: `http://localhost:${String(PORT)}`,
    env: { BAITHAK_BACKEND_URL: BACKEND },
    reuseExistingServer: !process.env.CI,
    timeout: 120_000,
  },
});

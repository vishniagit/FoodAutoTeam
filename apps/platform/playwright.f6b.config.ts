import { defineConfig } from "@playwright/test";
const fixtures = process.env.F6B_FIXTURES === "true";
export default defineConfig({
  testDir: "./e2e",
  testMatch: "f6b.spec.ts",
  workers: 1,
  fullyParallel: false,
  timeout: 60_000,
  outputDir: "/tmp/codex-F6b-browser",
  reporter: [
    ["list"],
    ["json", { outputFile: "/tmp/codex-F6b-work/playwright.json" }],
  ],
  use: {
    baseURL: "http://127.0.0.1:13158",
    viewport: { width: 1440, height: 1000 },
    trace: "off",
    screenshot: "off",
    serviceWorkers: "block",
  },
  webServer: fixtures
    ? [
        {
          command: "../../.venv/bin/python e2e/f6b-api.py",
          url: "http://127.0.0.2:13159/openapi.json",
          reuseExistingServer: true,
          timeout: 30_000,
          env: {
            PYTHONPYCACHEPREFIX: "/tmp/codex-F6b-work/pycache",
            TMPDIR: "/tmp/codex-F6b-work",
          },
          gracefulShutdown: { signal: "SIGTERM", timeout: 3000 },
        },
        {
          command:
            "node node_modules/vite/bin/vite.js --host 127.0.0.1 --port 13158 --strictPort",
          url: "http://127.0.0.1:13158",
          reuseExistingServer: true,
          env: {
            P4_API_ORIGIN: "http://127.0.0.2:13159",
            P4_CACHE_DIR: "/tmp/codex-F6b-work/vite-cache",
            TMPDIR: "/tmp/codex-F6b-work",
          },
          gracefulShutdown: { signal: "SIGTERM", timeout: 3000 },
        },
      ]
    : undefined,
});

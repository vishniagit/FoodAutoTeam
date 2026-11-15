import { defineConfig } from "@playwright/test";
import { browserOrigin, browserPort } from "./e2e/environment";
export default defineConfig({
  testDir: "./e2e",
  testIgnore: 'shell.spec.ts',
  snapshotPathTemplate: "../../docs/platform/reports/P1-baselines/{arg}{ext}",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 45000,
  expect: { timeout: 10000 },
  outputDir: "../../artifacts/platform/P1-browser",
  reporter: [
    ["list"],
    [
      "json",
      { outputFile: "../../artifacts/platform/P1-browser-results.json" },
    ],
  ],
  use: {
    baseURL: browserOrigin,
    viewport: { width: 1440, height: 1000 },
    trace: "retain-on-failure",
  },
  webServer: {
    command: `node node_modules/vite/bin/vite.js preview --host 127.0.0.1 --port ${browserPort} --strictPort`,
    url: `${browserOrigin}/lab`,
    reuseExistingServer: false,
    timeout: 20000,
    gracefulShutdown: { signal: "SIGTERM", timeout: 3000 },
  },
});

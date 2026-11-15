import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  testMatch: "products.spec.ts",
  workers: 1,
  fullyParallel: false,
  retries: 0,
  timeout: 120_000,
  expect: { timeout: 30_000 },
  outputDir: "/tmp/codex-P4-browser",
  reporter: [
    ["list"],
    ["json", { outputFile: "/tmp/codex-P4-work/browser-results.json" }],
  ],
  use: {
    baseURL: "http://127.0.0.1:13116",
    channel: "chromium",
    viewport: { width: 1440, height: 1000 },
    trace: "off",
    screenshot: "off",
    serviceWorkers: "block",
  },
});

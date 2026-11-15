import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  testMatch: "feedback.spec.ts",
  workers: 1,
  fullyParallel: false,
  retries: 0,
  timeout: 180_000,
  expect: { timeout: 30_000 },
  outputDir: "/tmp/codex-P11-browser",
  reporter: [
    ["list"],
    ["json", { outputFile: "/tmp/codex-P11-work/browser-results.json" }],
  ],
  use: {
    locale: "ru-RU",
    timezoneId: "UTC",
    actionTimeout: 30_000,
    baseURL: "http://127.0.0.1:13116",
    channel: "chromium",
    viewport: { width: 1440, height: 1000 },
    trace: "off",
    screenshot: "off",
    serviceWorkers: "block",
  },
});

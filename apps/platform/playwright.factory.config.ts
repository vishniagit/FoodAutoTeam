import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  testMatch: "factory.spec.ts",
  workers: 1,
  fullyParallel: false,
  retries: 0,
  timeout: 240_000,
  expect: { timeout: 30_000 },
  outputDir: "/tmp/codex-P10a-browser",
  reporter: [
    ["list"],
    ["json", { outputFile: "/tmp/codex-P10a-work/browser-results.json" }],
  ],
  use: {
    baseURL: "http://127.0.0.1:13114",
    locale: "ru-RU",
    timezoneId: "UTC",
    channel: "chromium",
    viewport: { width: 1440, height: 1000 },
    trace: "off",
    screenshot: "off",
    serviceWorkers: "block",
  },
});

import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  testMatch: "editor.spec.ts",
  workers: 1,
  fullyParallel: false,
  retries: 0,
  timeout: 180_000,
  expect: { timeout: 20_000 },
  outputDir: "/tmp/codex-P10b-browser",
  reporter: [
    ["list"],
    ["json", { outputFile: "/tmp/codex-P10b-work/browser-results.json" }],
  ],
  use: {
    baseURL: "http://127.0.0.1:13116",
    channel: "chromium",
    locale: "ru-RU",
    timezoneId: "UTC",
    viewport: { width: 1440, height: 1000 },
    trace: "off",
    screenshot: "off",
    serviceWorkers: "block",
    actionTimeout: 15_000,
  },
});

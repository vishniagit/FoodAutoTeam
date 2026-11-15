import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  testMatch: /p20(?:z-operations)?\.spec\.ts/,
  workers: 1,
  fullyParallel: false,
  retries: 0,
  timeout: 180_000,
  expect: { timeout: 20_000 },
  outputDir: "/tmp/codex-P20-browser",
  reporter: [
    ["list"],
    ["json", { outputFile: "/tmp/codex-P20-work/browser-results.json" }],
  ],
  use: {
    locale: "ru-RU",
    baseURL: "http://127.0.0.1:13126",
    channel: "chromium",
    viewport: { width: 1440, height: 1000 },
    actionTimeout: 20_000,
    navigationTimeout: 30_000,
    trace: "off",
    screenshot: "off",
    serviceWorkers: "block",
  },
});

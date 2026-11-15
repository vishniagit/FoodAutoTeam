import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  testMatch: "p2mobile.spec.ts",
  workers: 1,
  fullyParallel: false,
  retries: 0,
  timeout: 600_000,
  expect: { timeout: 30_000 },
  outputDir: "/tmp/codex-P2mobile-work/browser",
  reporter: [
    ["list"],
    ["json", { outputFile: "/tmp/codex-P2mobile-work/browser-results.json" }],
  ],
  use: {
    baseURL: "http://127.0.0.1:13112",
    channel: "chromium",
    locale: "ru-RU",
    timezoneId: "UTC",
    viewport: { width: 390, height: 844 },
    actionTimeout: 15_000,
    reducedMotion: "reduce",
    trace: "off",
    screenshot: "off",
    serviceWorkers: "block",
  },
});

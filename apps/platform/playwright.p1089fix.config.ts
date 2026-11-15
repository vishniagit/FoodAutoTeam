import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  testMatch: [
    "factory.spec.ts",
    "editor.spec.ts",
    "p89.spec.ts",
    "p1089fix.spec.ts",
  ],
  workers: 1,
  fullyParallel: false,
  retries: 0,
  timeout: 300_000,
  expect: { timeout: 30_000 },
  outputDir: "/tmp/codex-P1089fix-work/browser",
  reporter: [
    ["list"],
    ["json", { outputFile: "/tmp/codex-P1089fix-work/browser-results.json" }],
  ],
  use: {
    baseURL: "http://127.0.0.1:13112",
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

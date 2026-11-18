import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  testMatch: "t15.spec.ts",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 45000,
  expect: { timeout: 12000 },
  outputDir: "/tmp/codex-T15-browser/playwright",
  reporter: [
    ["list"],
    ["json", { outputFile: "/tmp/codex-T15-browser/results.json" }],
  ],
  use: {
    baseURL: "http://127.0.0.1:13202",
    viewport: { width: 1440, height: 1000 },
    locale: "ru-RU",
    timezoneId: "Europe/Moscow",
    trace: "retain-on-failure",
  },
});

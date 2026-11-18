import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  testMatch: "a16.spec.ts",
  outputDir: "/tmp/codex-A16-work/browser-results",
  workers: 1,
  timeout: 65_000,
  expect: { timeout: 15_000 },
  use: {
    baseURL: process.env.A16_ORIGIN ?? "http://127.0.0.1:13204",
    viewport: { width: 1440, height: 1000 },
    locale: "ru-RU",
    timezoneId: "Europe/Moscow",
    serviceWorkers: "block",
  },
});

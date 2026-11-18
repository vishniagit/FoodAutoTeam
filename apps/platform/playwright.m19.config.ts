import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  testMatch: "m19.spec.ts",
  outputDir: "/tmp/codex-M19-work/browser-results",
  workers: 1,
  timeout: 60_000,
  expect: { timeout: 10_000 },
  use: {
    baseURL: process.env.M19_ORIGIN ?? "http://127.0.0.1:13208",
    viewport: { width: 1440, height: 1000 },
    locale: "ru-RU",
    timezoneId: "Europe/Moscow",
    serviceWorkers: "block",
    actionTimeout: 20_000,
    reducedMotion: "reduce",
    launchOptions: {
      executablePath: process.env.M19_CHROMIUM,
      args: ["--disable-dev-shm-usage"],
    },
  },
});

import { defineConfig } from "@playwright/test";
const work = process.env.E4_WORK_DIR || "/tmp/codex-E4-work";
export default defineConfig({
  testDir: "./e2e",
  testMatch: "e4.spec.ts",
  workers: 1,
  retries: 0,
  timeout: 90000,
  expect: { timeout: 15000 },
  outputDir: work + "/browser",
  reporter: [["list"], ["json", { outputFile: work + "/browser.json" }]],
  use: {
    baseURL: "http://127.0.0.1:13172",
    viewport: { width: 1440, height: 1000 },
    locale: "ru-RU",
    timezoneId: "Europe/Moscow",
    trace: "off",
    screenshot: "off",
    serviceWorkers: "block",
    launchOptions: {
      executablePath: process.env.E4_CHROMIUM,
      args: [
        "--no-sandbox",
        "--disable-gpu",
        "--disable-dev-shm-usage",
        "--renderer-process-limit=2",
      ],
    },
  },
});

import { defineConfig } from "@playwright/test";
const work = process.env.W4_WORK_DIR || "/tmp/codex-W4-work";
export default defineConfig({
  testDir: "./e2e",
  testMatch: "w4.spec.ts",
  workers: 1,
  retries: 0,
  timeout: 300000,
  expect: { timeout: 15000 },
  outputDir: work + "/browser",
  reporter: [["list"], ["json", { outputFile: work + "/browser.json" }]],
  use: {
    actionTimeout: 15000,
    baseURL: "http://127.0.0.1:13162",
    viewport: { width: 1440, height: 1000 },
    locale: "ru-RU",
    timezoneId: "Europe/Moscow",
    trace: "off",
    screenshot: "off",
    serviceWorkers: "block",
    launchOptions: {
      executablePath: process.env.W4_CHROMIUM,
      args: ["--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage", "--renderer-process-limit=2"],
    },
  },
});

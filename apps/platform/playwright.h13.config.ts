import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e", testMatch: "h13.spec.ts", workers: 1, timeout: 180000,
  expect: { timeout: 45000 }, outputDir: "/tmp/codex-H13-work/browser",
  reporter: [["list"], ["json", { outputFile: "/tmp/codex-H13-work/browser.json" }]],
  use: { baseURL: "http://127.0.0.1:13176", viewport: { width: 1440, height: 1000 }, locale: "ru-RU", timezoneId: "Europe/Moscow", trace: "off", screenshot: "off", serviceWorkers: "block",
    launchOptions: { executablePath: process.env.H13_CHROMIUM, args: ["--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage", "--renderer-process-limit=2"] } },
});

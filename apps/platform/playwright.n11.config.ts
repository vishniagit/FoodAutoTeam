import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  testMatch: "n11.spec.ts",
  workers: 1,
  retries: 0,
  timeout: 90000,
  expect: { timeout: 15000 },
  outputDir: "/tmp/codex-N11-work/browser",
  reporter: [
    ["list"],
    ["json", { outputFile: "/tmp/codex-N11-work/browser.json" }],
  ],
  use: {
    actionTimeout: 15000,
    baseURL: "http://127.0.0.1:13180",
    viewport: { width: 1440, height: 1000 },
    locale: "ru-RU",
    timezoneId: "Europe/Moscow",
    trace: "off",
    screenshot: "off",
    serviceWorkers: "block",
    launchOptions: {
      executablePath: process.env.N11_CHROMIUM,
      args: [
        "--no-sandbox",
        "--disable-gpu",
        "--disable-dev-shm-usage",
        "--renderer-process-limit=2",
      ],
    },
  },
});

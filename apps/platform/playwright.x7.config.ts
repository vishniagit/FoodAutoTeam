import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  testMatch: "expenses-x7.spec.ts",
  workers: 1,
  retries: 0,
  timeout: 240000,
  expect: { timeout: 30000 },
  outputDir: "/tmp/codex-X7-work/browser",
  reporter: [
    ["list"],
    ["json", { outputFile: "/tmp/codex-X7-work/browser.json" }],
  ],
  use: {
    baseURL: "http://127.0.0.1:13174",
    actionTimeout: 15000,
    navigationTimeout: 30000,
    locale: "ru-RU",
    viewport: { width: 1440, height: 1000 },
    launchOptions: {
      executablePath: process.env.CH,
      args: ["--disable-gpu", "--renderer-process-limit=2"],
    },
    trace: "off",
    screenshot: "off",
    video: "off",
    serviceWorkers: "block",
  },
});

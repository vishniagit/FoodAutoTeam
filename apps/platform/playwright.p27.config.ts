import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  testMatch: "p27.spec.ts",
  workers: 1,
  retries: 0,
  timeout: 120_000,
  expect: { timeout: 15_000 },
  outputDir: "/tmp/codex-P27-work/browser",
  reporter: [
    ["list"],
    ["json", { outputFile: "/tmp/codex-P27-work/browser.json" }],
  ],
  use: {
    baseURL: "http://127.0.0.1:13140",
    locale: "ru-RU",
    channel: "chromium",
    launchOptions: { args: ["--disable-gpu", "--renderer-process-limit=2"] },
    viewport: { width: 1440, height: 1000 },
    trace: "off",
    screenshot: "off",
    serviceWorkers: "block",
  },
});

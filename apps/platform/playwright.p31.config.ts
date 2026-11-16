import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  testMatch: "p31.spec.ts",
  workers: 1,
  retries: 0,
  timeout: 90000,
  expect: { timeout: 15000 },
  outputDir: "/tmp/codex-P31-work/browser",
  reporter: [
    ["list"],
    ["json", { outputFile: "/tmp/codex-P31-work/browser.json" }],
  ],
  use: {
    baseURL: "http://127.0.0.1:13168",
    viewport: { width: 1440, height: 900 },
    serviceWorkers: "block",
    trace: "off",
    screenshot: "off",
    launchOptions: {
      executablePath: process.env.CH,
      args: [
        "--no-sandbox",
        "--disable-gpu",
        "--renderer-process-limit=1",
        "--disable-dev-shm-usage",
      ],
    },
  },
});

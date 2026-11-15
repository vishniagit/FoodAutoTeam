import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  testMatch: "p16.spec.ts",
  workers: 1,
  retries: 0,
  timeout: 60_000,
  expect: { timeout: 15_000 },
  outputDir: process.env.P16_OUTPUT_DIR ?? "/tmp/codex-P16-results",
  reporter: [["list"]],
  use: {
    baseURL: "http://127.0.0.1:13116",
    channel: "chromium",
    locale: "ru-RU",
    viewport: { width: 1440, height: 1000 },
    trace: "off",
    screenshot: "off",
    serviceWorkers: "block",
  },
});

import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  testMatch: "p18.spec.ts",
  workers: 1,
  fullyParallel: false,
  retries: 0,
  timeout: 120_000,
  expect: { timeout: 15_000 },
  outputDir: "/tmp/codex-P18-browser",
  reporter: [
    ["list"],
    ["json", { outputFile: "/tmp/codex-P18-work/browser-results.json" }],
  ],
  use: {
    baseURL: "http://127.0.0.1:13120",
    locale: "ru-RU",
    channel: "chromium",
    viewport: { width: 1440, height: 1000 },
    trace: "off",
    screenshot: "off",
    serviceWorkers: "block",
  },
});

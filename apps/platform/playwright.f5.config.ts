import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  testMatch: "f5.spec.ts",
  workers: 1,
  fullyParallel: false,
  retries: 0,
  timeout: 180000,
  expect: { timeout: 30000 },
  outputDir: "/tmp/codex-F5-browser",
  reporter: [
    ["list"],
    ["json", { outputFile: "/tmp/codex-F5-browser-results.json" }],
  ],
  use: {
    baseURL: "http://127.0.0.1:13152",
    locale: "ru-RU",
    channel: "chromium",
    viewport: { width: 1440, height: 1000 },
    trace: "off",
    screenshot: "off",
    serviceWorkers: "block",
  },
});

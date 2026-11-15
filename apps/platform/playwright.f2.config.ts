import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  testMatch: ["finance-f2.spec.ts"],
  workers: 1,
  fullyParallel: false,
  retries: 0,
  timeout: 240000,
  expect: { timeout: 45000 },
  outputDir: "/tmp/codex-F2-work/browser",
  reporter: [
    ["list"],
    ["json", { outputFile: "/tmp/codex-F2-work/browser-results.json" }],
  ],
  use: {
    baseURL: "http://127.0.0.1:13146",
    locale: "ru-RU",
    channel: "chromium",
    viewport: { width: 1440, height: 1000 },
    trace: "off",
    screenshot: "off",
    video: "off",
    serviceWorkers: "block",
  },
});

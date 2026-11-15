import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  testMatch: "p26.spec.ts",
  workers: 1,
  retries: 0,
  timeout: 240_000,
  expect: { timeout: 15000 },
  outputDir: "/tmp/codex-P26-work/browser",
  reporter: [
    ["list"],
    ["json", { outputFile: "/tmp/codex-P26-work/browser-results.json" }],
  ],
  use: {
    baseURL: "http://127.0.0.1:13136",
    channel: "chromium",
    locale: "ru-RU",
    viewport: { width: 1440, height: 1000 },
    trace: "off",
    screenshot: "off",
    serviceWorkers: "block",
  },
});

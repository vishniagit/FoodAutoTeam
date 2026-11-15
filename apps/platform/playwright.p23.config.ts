import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  testMatch: "p23.spec.ts",
  workers: 1,
  retries: 0,
  timeout: 90000,
  expect: { timeout: 15000 },
  outputDir: "/tmp/codex-P23-work/browser",
  reporter: [
    ["list"],
    ["json", { outputFile: "/tmp/codex-P23-work/browser.json" }],
  ],
  use: {
    baseURL: "http://127.0.0.1:13132",
    channel: "chromium",
    launchOptions: { args: ["--disable-gpu", "--renderer-process-limit=2"] },
    viewport: { width: 1440, height: 1000 },
    trace: "off",
    screenshot: "off",
    serviceWorkers: "block",
  },
});

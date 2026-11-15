import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  testMatch: "p17.spec.ts",
  workers: 1,
  fullyParallel: false,
  retries: 0,
  timeout: 120_000,
  expect: { timeout: 20_000 },
  outputDir: "/tmp/codex-P17-work/browser",
  reporter: [["list"]],
  use: {
    baseURL: process.env.P17_BROWSER_ORIGIN ?? "http://127.0.0.1:13118",
    channel: "chromium",
    viewport: { width: 1440, height: 1000 },
    trace: "off",
    screenshot: "off",
    serviceWorkers: "block",
    reducedMotion: "reduce",
    launchOptions: { args: ["--disable-gpu"] },
  },
});

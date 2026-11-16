import { defineConfig } from "@playwright/test";
const work = "/tmp/codex-R3-work";
export default defineConfig({
  testDir: "./e2e",
  testMatch: "r3.spec.ts",
  workers: 1,
  retries: 0,
  timeout: 180000,
  expect: { timeout: 20000 },
  outputDir: `${work}/browser`,
  reporter: [["list"], ["json", { outputFile: `${work}/playwright.json` }]],
  use: {
    actionTimeout: 15000,
    navigationTimeout: 30000,
    baseURL: "http://127.0.0.1:13170",
    trace: "off",
    screenshot: "off",
    serviceWorkers: "block",
    launchOptions: {
      executablePath: process.env.CH,
      args: ["--no-sandbox", "--disable-dev-shm-usage"],
    },
  },
});

import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  testMatch: "a9.spec.ts",
  workers: 1,
  retries: 0,
  timeout: 60000,
  expect: { timeout: 15000 },
  outputDir: "/tmp/codex-A9-browser-results",
  reporter: [
    ["list"],
    ["json", { outputFile: "/tmp/codex-A9-work/browser-results.json" }],
  ],
  use: {
    baseURL: "http://127.0.0.1:13182",
    viewport: { width: 1440, height: 1000 },
    trace: "off",
    launchOptions: {
      executablePath: process.env.CH,
      args: ["--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage"],
    },
  },
});

import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  testMatch: "n8.spec.ts",
  workers: 1,
  fullyParallel: false,
  timeout: 60000,
  outputDir: "/tmp/codex-N8-work/playwright",
  reporter: "list",
  use: {
    baseURL: "http://127.0.0.2:13180",
    viewport: { width: 1440, height: 1000 },
    trace: "off",
    screenshot: "off",
    serviceWorkers: "block",
    launchOptions: { executablePath: process.env.CH },
  },
});

import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e", testMatch: "stability-x1.spec.ts", workers: 1,
  timeout: 90_000, expect: { timeout: 20_000 },
  outputDir: "/tmp/codex-X1-playwright",
  reporter: [["list"], ["json", { outputFile: "../../docs/platform/reports/X1-evidence/playwright.json" }]],
  use: { baseURL: "http://127.0.0.1:13188", viewport: { width: 1440, height: 1000 },
    trace: "off", screenshot: "off", serviceWorkers: "block" },
});

import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  testMatch: "f1b.spec.ts",
  workers: 1,
  retries: 0,
  timeout: 120000,
  expect: { timeout: 20000 },
  outputDir: "/tmp/codex-F1b-work/playwright",
  reporter: [
    ["list"],
    [
      "json",
      { outputFile: "../../docs/platform/reports/F1b-evidence/browser.json" },
    ],
  ],
  use: {
    baseURL: "http://127.0.0.1:13160",
    viewport: { width: 1440, height: 1000 },
    trace: "off",
    video: "off",
    screenshot: "off",
  },
});

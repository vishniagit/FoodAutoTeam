import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  testMatch: ["p34fix.spec.ts", "p3.spec.ts", "products.spec.ts"],
  workers: 1,
  fullyParallel: false,
  retries: 0,
  timeout: 180_000,
  expect: { timeout: 30_000 },
  outputDir: "/tmp/codex-P34fix-browser",
  reporter: [
    ["list"],
    ["json", { outputFile: "/tmp/codex-P34fix-work/browser-results.json" }],
  ],
  use: {
    baseURL: "http://127.0.0.1:13114",
    channel: "chromium",
    viewport: { width: 1440, height: 1000 },
    trace: "off",
    screenshot: "off",
    serviceWorkers: "block",
  },
});

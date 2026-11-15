import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  testMatch: [
    "sales.spec.ts",
    "finance.spec.ts",
    "p3.spec.ts",
    "products.spec.ts",
    "p56fix.spec.ts",
  ],
  workers: 1,
  fullyParallel: false,
  retries: 0,
  timeout: 240_000,
  expect: { timeout: 30_000 },
  outputDir: "/tmp/codex-P56fix-work/browser",
  reporter: [
    ["list"],
    ["json", { outputFile: "/tmp/codex-P56fix-work/browser-results.json" }],
  ],
  use: {
    locale: "en-US", // The Russian picker must work even on an English OS.
    baseURL: "http://127.0.0.1:13112",
    channel: "chromium",
    viewport: { width: 1440, height: 1000 },
    trace: "off",
    screenshot: "off",
    serviceWorkers: "block",
  },
});

import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  testMatch: "p13c.spec.ts",
  workers: 1,
  fullyParallel: false,
  retries: 0,
  timeout: 60_000,
  expect: { timeout: 15_000 },
  outputDir: process.env.P13C_OUTPUT_DIR ?? "/tmp/codex-P13c-browser",
  reporter: [
    ["list"],
    [
      "json",
      {
        outputFile: `${process.env.P13C_OUTPUT_DIR ?? "/tmp/codex-P13c-work"}/browser-results.json`,
      },
    ],
  ],
  use: {
    baseURL: `http://${process.env.P13C_BIND_HOST ?? "127.0.0.1"}:13118`,
    channel: "chromium",
    viewport: { width: 1440, height: 1000 },
    trace: "off",
    screenshot: "off",
    serviceWorkers: "block",
  },
});

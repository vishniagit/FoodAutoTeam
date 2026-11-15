import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  testMatch: "p12.spec.ts",
  workers: 1,
  fullyParallel: false,
  retries: 0,
  timeout: 360_000,
  expect: { timeout: 30_000 },
  outputDir: "/tmp/codex-P12-browser",
  reporter: [
    ["list"],
    ["json", { outputFile: "/tmp/codex-P12-work/browser-results.json" }],
  ],
  use: {
    locale: "ru-RU",
    baseURL: `http://${process.env.P12_BIND_HOST ?? "127.0.0.1"}:13118`,
    channel: "chromium",
    viewport: { width: 1440, height: 1000 },
    trace: "off",
    screenshot: "off",
    serviceWorkers: "block",
  },
});

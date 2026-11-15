import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  testMatch: "p19.spec.ts",
  workers: 1,
  fullyParallel: false,
  retries: 0,
  timeout: 480_000,
  expect: { timeout: 20_000 },
  outputDir: "/tmp/codex-P19-work/browser",
  reporter: [
    ["list"],
    ["json", { outputFile: "/tmp/codex-P19-work/playwright.json" }],
  ],
  use: {
    baseURL: "http://127.0.0.1:13122",
    navigationTimeout: 30_000,
    actionTimeout: 20_000,
    channel: "chromium",
    locale: "ru-RU",
    viewport: { width: 1440, height: 1000 },
    reducedMotion: "reduce",
    serviceWorkers: "block",
    trace: "off",
    screenshot: "off",
  },
});

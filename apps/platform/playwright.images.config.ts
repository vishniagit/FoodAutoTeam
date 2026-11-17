import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  testMatch: "images.spec.ts",
  workers: 1,
  retries: 0,
  timeout: 90_000,
  expect: { timeout: 20_000 },
  outputDir: process.env.G12_BROWSER_DIR || "/tmp/codex-G12-work/browser",
  reporter: [
    ["list"],
    [
      "json",
      {
        outputFile:
          process.env.G12_BROWSER_REPORT || "/tmp/codex-G12-work/browser.json",
      },
    ],
  ],
  use: {
    actionTimeout: 15_000,
    baseURL: "http://127.0.0.1:13194",
    locale: "ru-RU",
    serviceWorkers: "block",
    viewport: { width: 1440, height: 1000 },
    trace: "off",
    screenshot: "off",
    launchOptions: {
      executablePath: process.env.CH,
      args: ["--no-sandbox", "--disable-dev-shm-usage"],
    },
  },
});

import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e", testMatch: "c11.spec.ts", workers: 1, retries: 0,
  timeout: 120_000, expect: { timeout: 20_000 },
  outputDir: "/tmp/codex-C11-work/browser", reporter: [["list"], ["json", { outputFile: "/tmp/codex-C11-work/browser.json" }]],
  use: { baseURL: "http://127.0.0.1:13188", viewport: { width: 1440, height: 1000 }, locale: "ru-RU", reducedMotion: "reduce",
    actionTimeout: 15_000, navigationTimeout: 30_000, serviceWorkers: "block", trace: "off", screenshot: "off", video: "off",
    launchOptions: { executablePath: process.env.CH, args: ["--disable-gpu", "--renderer-process-limit=2"] },
  },
});

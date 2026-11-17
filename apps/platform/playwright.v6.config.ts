import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  testMatch: "v6.spec.ts",
  workers: 1,
  retries: 0,
  timeout: 60_000,
  outputDir: "/tmp/codex-V6-work/browser",
  reporter: [
    ["list"],
    ["json", { outputFile: "/tmp/codex-V6-work/browser.json" }],
  ],
  use: {
    baseURL: "http://127.0.0.1:13170",
    viewport: { width: 1440, height: 960 },
    trace: "off",
    screenshot: "off",
    serviceWorkers: "block",
    reducedMotion: "reduce",
    launchOptions: {
      executablePath: process.env.CH,
      args: ["--no-sandbox", "--js-flags=--max-old-space-size=192"],
    },
  },
});

import { defineConfig } from "@playwright/test";
const work = process.env.TMPDIR || "/tmp/codex-L1-browser";
export default defineConfig({
  testDir: "./e2e",
  testMatch: "l1.spec.ts",
  workers: 1,
  fullyParallel: false,
  timeout: 60_000,
  outputDir: `${work}/l1-browser`,
  reporter: [["list"], ["json", { outputFile: `${work}/l1-browser.json` }]],
  use: {
    baseURL: process.env.L1_BASE || "http://127.0.0.1:13194",
    viewport: { width: 1440, height: 1000 },
    serviceWorkers: "block",
    reducedMotion: "reduce",
    locale: "ru-RU",
    trace: "off",
    screenshot: "off",
    video: "off",
    launchOptions: {
      executablePath: process.env.CH,
      args: ["--no-sandbox", "--disable-dev-shm-usage"],
    },
  },
});

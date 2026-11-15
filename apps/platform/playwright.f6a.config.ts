import { defineConfig } from "@playwright/test";
const work = process.env.F6A_WORK_DIR || "/tmp/codex-F6a-work";
export default defineConfig({
  testDir: "./e2e",
  testMatch: "f6a.spec.ts",
  workers: 1,
  retries: 0,
  timeout: 600000,
  expect: {timeout: 20000},
  outputDir: `${work}/browser`,
  reporter: [["list"], ["json", { outputFile: `${work}/playwright.json` }]],
  use: {
    baseURL: "http://127.0.0.1:13156",
    trace: "off",
    screenshot: "off",
    serviceWorkers: "block",
    launchOptions: {
      executablePath:
        process.env.F6A_CHROMIUM ||
        "/home/vishnia/Foodautoteam-wt/F6a/.tools/browsers/chromium-1243/chrome-linux64/chrome",
      args: ["--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage"],
    },
  },
});

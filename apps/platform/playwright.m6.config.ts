import { defineConfig } from "@playwright/test";

if (!process.env.TMPDIR?.startsWith("/tmp/codex-M6-"))
  throw new Error("M6 requires its own TMPDIR");

export default defineConfig({
  testDir: "./e2e",
  testMatch: "m6.spec.ts",
  workers: 1,
  timeout: 240_000,
  expect: { timeout: 20_000 },
  outputDir: `${process.env.TMPDIR}/playwright`,
  reporter: [
    ["list"],
    ["json", { outputFile: `${process.env.TMPDIR}/browser.json` }],
  ],
  use: {
    baseURL: "http://127.0.0.1:13172",
    actionTimeout: 10_000,
    viewport: { width: 390, height: 844 },
    reducedMotion: "reduce",
    serviceWorkers: "block",
    trace: "off",
    screenshot: "off",
    video: "off",
    launchOptions: {
      executablePath: process.env.CH,
      args: ["--no-sandbox", "--disable-dev-shm-usage"],
    },
  },
});

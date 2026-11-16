import { defineConfig } from "@playwright/test";

if (!process.env.TMPDIR?.startsWith("/tmp/codex-V3-"))
  throw new Error("V3 requires its own TMPDIR");

export default defineConfig({
  testDir: "./e2e",
  testMatch: "v3.spec.ts",
  workers: 1,
  timeout: 90_000,
  expect: { timeout: 20_000 },
  outputDir: `${process.env.TMPDIR}/playwright`,
  reporter: [["list"], ["json", { outputFile: `${process.env.TMPDIR}/browser.json` }]],
  use: {
    baseURL: "http://127.0.0.1:13186",
    viewport: { width: 1440, height: 1000 },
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

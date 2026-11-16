import { defineConfig } from "@playwright/test";

if (!process.env.TMPDIR?.startsWith("/tmp/codex-V1-"))
  throw new Error("V1 requires its own TMPDIR");

export default defineConfig({
  testDir: "./e2e",
  testMatch: "v1.spec.ts",
  workers: 1,
  timeout: 90_000,
  expect: { timeout: 20_000 },
  outputDir: `${process.env.TMPDIR}/playwright`,
  reporter: [
    ["list"],
    ["json", { outputFile: `${process.env.TMPDIR}/browser.json` }],
  ],
  use: {
    baseURL: process.env.V1_BASE_ORIGIN || "http://127.0.0.1:13178",
    trace: "off",
    screenshot: "off",
    video: "off",
    serviceWorkers: "block",
    launchOptions: {
      executablePath: process.env.CH,
      args: ["--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage"],
    },
  },
});

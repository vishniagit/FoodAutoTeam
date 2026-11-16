import { defineConfig } from "@playwright/test";

if (!process.env.TMPDIR?.startsWith("/tmp/codex-V2-"))
  throw new Error("V2 requires a private TMPDIR");
export default defineConfig({
  webServer: {
    command: "../../.tools/node/bin/node e2e/v2-vite.mjs",
    url: "http://127.0.0.1:13184",
    reuseExistingServer: true,
    timeout: 30_000,
  },
  testDir: "./e2e",
  testMatch: process.env.V2_REGRESSION
    ? `${process.env.V2_REGRESSION}.spec.ts`
    : "v2.spec.ts",
  workers: 1,
  timeout: 120_000,
  expect: { timeout: 25_000 },
  outputDir: `${process.env.TMPDIR}/playwright`,
  reporter: [
    ["list"],
    [
      "json",
      {
        outputFile: `${process.env.TMPDIR}/browser-${process.env.V2_REGRESSION || "v2"}.json`,
      },
    ],
  ],
  use: {
    baseURL: "http://127.0.0.1:13184",
    viewport: { width: 1440, height: 960 },
    trace: "off",
    screenshot: "off",
    video: "off",
    serviceWorkers: "block",
    reducedMotion: "reduce",
    launchOptions: {
      executablePath: process.env.CH,
      args: ["--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage"],
    },
  },
});

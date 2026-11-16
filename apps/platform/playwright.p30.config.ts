import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  testMatch: "p30.spec.ts",
  workers: 1,
  retries: 0,
  timeout: 120_000,
  expect: { timeout: 20_000 },
  outputDir: "/tmp/codex-P30-work/browser",
  reporter: [
    ["list"],
    [
      "json",
      {
        outputFile:
          process.env.P30_REPORT ?? "/tmp/codex-P30-work/browser-results.json",
      },
    ],
  ],
  use: {
    baseURL: "http://127.0.0.1:13166",
    viewport: { width: 1440, height: 1000 },
    trace: "off",
    screenshot: "off",
    launchOptions: {
      executablePath: process.env.CH,
      args: [
        "--no-sandbox",
        "--enable-unsafe-swiftshader",
        "--use-gl=angle",
        "--use-angle=swiftshader",
      ],
    },
  },
});

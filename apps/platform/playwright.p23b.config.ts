import { defineConfig } from "@playwright/test";
const work = process.env.P23B_WORK_DIR ?? "/tmp/codex-P23b-work";
export default defineConfig({
  testDir: "./e2e",
  testMatch: `${process.env.P23B_SUITE ?? "p23b"}.spec.ts`,
  workers: 1,
  retries: 0,
  timeout: process.env.P23B_SUITE === "p19" ? 480000 : 120000,
  expect: { timeout: 15000 },
  outputDir: `${work}/browser-${process.env.P23B_SUITE ?? "p23b"}`,
  reporter: [
    ["list"],
    [
      "json",
      {
        outputFile: `${work}/${process.env.P23B_SUITE ?? "p23b"}-browser.json`,
      },
    ],
  ],
  use: {
    baseURL: "http://127.0.0.1:13144",
    channel: "chromium",
    launchOptions: { args: ["--disable-gpu", "--renderer-process-limit=2"] },
    viewport: { width: 1440, height: 1000 },
    trace: "off",
    screenshot: "off",
    serviceWorkers: "block",
  },
});

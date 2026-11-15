import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  testMatch: "p13a.spec.ts",
  workers: 1,
  retries: 0,
  timeout: 90_000,
  expect: { timeout: 15000 },
  outputDir: "/tmp/codex-P13a-browser",
  reporter: [
    ["list"],
    ["json", { outputFile: "/tmp/codex-P13a-work/browser.json" }],
  ],
  use: {
    baseURL: `http://${process.env.P13A_BIND_HOST ?? "127.0.0.1"}:13114`,
    channel: "chromium",
    viewport: { width: 1440, height: 1000 },
    trace: "off",
    screenshot: "off",
    serviceWorkers: "block",
  },
});

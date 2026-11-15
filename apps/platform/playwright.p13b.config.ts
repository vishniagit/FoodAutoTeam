import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  testMatch: "p13b.spec.ts",
  workers: 1,
  fullyParallel: false,
  retries: 0,
  timeout: 180_000,
  expect: { timeout: 20_000 },
  outputDir: "/tmp/codex-P13b-browser",
  reporter: [
    ["list"],
    ["json", { outputFile: "/tmp/codex-P13b-work/browser-results.json" }],
  ],
  use: {
    baseURL: `http://${process.env.P13B_BIND_HOST ?? "127.0.0.1"}:13116`,
    locale: "ru-RU",
    channel: "chromium",
    viewport: { width: 1440, height: 1000 },
    trace: "off",
    screenshot: "off",
    serviceWorkers: "block",
  },
});

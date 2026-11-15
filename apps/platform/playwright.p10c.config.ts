import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  testMatch: "p10c.spec.ts",
  workers: 1,
  retries: 0,
  timeout: 180_000,
  expect: { timeout: 20_000 },
  outputDir: "/tmp/codex-P10c-browser",
  reporter: [
    ["list"],
    ["json", { outputFile: "/tmp/codex-P10c-work/browser-results.json" }],
  ],
  use: {
    baseURL: "http://127.0.0.1:13125",
    channel: "chromium",
    launchOptions: {
      env: {
        ...process.env,
        LD_LIBRARY_PATH: new URL(
          "../../.tools/browser-libs/root/usr/lib/x86_64-linux-gnu",
          import.meta.url,
        ).pathname,
        FONTCONFIG_FILE: new URL(
          "../../.tools/browser-libs/fonts.conf",
          import.meta.url,
        ).pathname,
      },
    },
    locale: "ru-RU",
    timezoneId: "UTC",
    viewport: { width: 1440, height: 1000 },
    trace: "off",
    screenshot: "off",
    serviceWorkers: "block",
  },
});

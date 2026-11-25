import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  testMatch: "ms8.spec.ts",
  outputDir: "/tmp/codex-MS8-work/browser",
  workers: 1,
  retries: 0,
  timeout: 90_000,
  expect: { timeout: 15_000 },
  use: {
    baseURL: "http://127.0.0.1:13270",
    locale: "ru-RU",
    actionTimeout: 12_000,
    reducedMotion: "reduce",
    serviceWorkers: "block",
    launchOptions: { args: ["--disable-gpu", "--renderer-process-limit=2", "--disable-background-networking"] },
  },
});

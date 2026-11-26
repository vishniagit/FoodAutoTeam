import { join } from "node:path";
import { defineConfig } from "@playwright/test";

const work = process.env.TMPDIR;
if (!work?.startsWith("/tmp/codex-GD-"))
  throw new Error("GD requires its own /tmp/codex-GD-* directory");

export default defineConfig({
  testDir: "e2e",
  testMatch: "gd.spec.ts",
  workers: 1,
  timeout: 600_000,
  expect: { timeout: 8_000 },
  outputDir: join(work, "playwright"),
  use: {
    baseURL: "http://127.0.0.1:13284",
    viewport: { width: 1440, height: 900 },
    locale: "ru-RU",
    timezoneId: "Europe/Moscow",
    colorScheme: "light",
    actionTimeout: 8_000,
    reducedMotion: "reduce",
    serviceWorkers: "block",
    launchOptions: {
      executablePath: process.env.CH,
      args: [
        "--disable-gpu",
        "--disable-background-networking",
        "--renderer-process-limit=2",
      ],
    },
  },
});

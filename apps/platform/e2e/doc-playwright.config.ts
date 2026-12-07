import { join } from "node:path";
import { defineConfig } from "@playwright/test";

const work = process.env.TMPDIR;
const prefix = process.env.DOC_WORK_PREFIX;
if (!work || !prefix || !/^\/tmp\/codex-[A-Z0-9]+-browser-[a-zA-Z0-9_]+$/.test(work) ||
    !work.startsWith(`/tmp/${prefix}-`)) {
  throw new Error("Запустите стенд через e2e/doc-run.sh.");
}

export default defineConfig({
  testDir: ".",
  testMatch: ["doc-shots.spec.ts", "nav1-doc.spec.ts", "ext1.spec.ts", "tbldel.spec.ts", "in1.spec.ts", "bank1.spec.ts"],
  workers: 1,
  timeout: 1_500_000,
  expect: { timeout: 6_000 },
  outputDir: join(work, "playwright"),
  use: {
    baseURL: process.env.DOC_ORIGIN,
    viewport: { width: 1440, height: 900 },
    deviceScaleFactor: 1,
    locale: "ru-RU",
    timezoneId: "Europe/Moscow",
    colorScheme: "light",
    actionTimeout: 5_000,
    navigationTimeout: 15_000,
    reducedMotion: "reduce",
    serviceWorkers: "block",
    launchOptions: {
      executablePath: process.env.CH,
      args: ["--disable-gpu", "--renderer-process-limit=2"],
    },
  },
});

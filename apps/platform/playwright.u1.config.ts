import { defineConfig } from "@playwright/test";
import { resolve } from "node:path";
export default defineConfig({
  testDir: "./e2e", testMatch: "u1.spec.ts", workers: 1, retries: 0, timeout: 240_000,
  expect: { timeout: 30000 }, outputDir: "/tmp/codex-U1-work/browser",
  reporter: [["list"], ["json", { outputFile: "/tmp/codex-U1-work/browser.json" }]],
  use: { baseURL: "http://127.0.0.1:13164", locale: "ru-RU", channel: "chromium",
    launchOptions: { args: ["--disable-gpu", "--renderer-process-limit=2"], env: { ...process.env,
      LD_LIBRARY_PATH: [".tools/browser-libs/root/usr/lib/x86_64-linux-gnu", ".tools/browser-libs/root/lib/x86_64-linux-gnu", ".tools/browser-extra-libs/root/usr/lib/x86_64-linux-gnu"].map(path => resolve("../..", path)).join(":"),
      FONTCONFIG_FILE: resolve("../../.tools/browser-libs/fonts.conf"), XDG_CACHE_HOME: "/tmp/codex-U1-work/browser-cache" } },
    viewport: { width: 1440, height: 1000 }, trace: "off", screenshot: "off", serviceWorkers: "block" },
});
